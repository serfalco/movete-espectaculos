"""MoVeTe — Publica en Instagram y Facebook las piezas que armó generar_redes.py.

Lee Movete-info/redes/<jueves>/manifest.json y publica lo que toca HOY (hora
de Argentina):
  - el jueves: el carrusel del finde en Instagram y Facebook;
  - todos los días: la historia "Hoy en La Plata" en Instagram y el mismo
    plan del día, con links, como foto en la página de Facebook.

Usa solo la API oficial de Meta (gratis). Lo que ya se publicó queda anotado en
redes/<jueves>/publicado.json: si el workflow corre dos veces el mismo día, no
se repite nada.

Variables de entorno (secrets del repo Movete-info):
  META_TOKEN    token de la página de Facebook (con permiso de publicar en IG)
  META_PAGE_ID  id de la página de Facebook
  META_IG_ID    id de la cuenta profesional de Instagram vinculada
  GRAPH_VERSION opcional, por defecto v23.0

Sin esas variables no hace nada y termina bien: las redes están "apagadas".

Uso:
    python publicar_redes.py --redes ../Movete-info/redes
    python publicar_redes.py --redes ../Movete-info/redes --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("America/Argentina/Buenos_Aires")
JUEVES = 3


def jueves_de_edicion(d: date) -> date:
    return d - timedelta(days=(d.weekday() - JUEVES) % 7)


class ErrorMeta(Exception):
    pass


class Meta:
    def __init__(self, token: str, page_id: str, ig_id: str, version: str):
        self.token, self.page_id, self.ig_id = token, page_id, ig_id
        self.base = f"https://graph.facebook.com/{version}"
        self.version = version
        self._token_pagina: str | None = None

    def token_pagina(self) -> str:
        """Facebook publica en la página solo con un token DE la página.

        El del usuario del sistema sirve para Instagram; con él se pide el de
        la página (tampoco vence).
        """
        if not self._token_pagina:
            r = self._llamar("GET", self.page_id, {"fields": "access_token"})
            if not r.get("access_token"):
                raise ErrorMeta("No se pudo obtener el token de la página")
            self._token_pagina = r["access_token"]
        return self._token_pagina

    def _llamar(self, metodo: str, ruta: str, datos: dict | None = None,
                token: str | None = None) -> dict:
        datos = dict(datos or {}, access_token=token or self.token)
        cuerpo = urllib.parse.urlencode(datos).encode()
        url = f"{self.base}/{ruta}"
        if metodo == "GET":
            url, cuerpo = f"{url}?{cuerpo.decode()}", None
        req = urllib.request.Request(url, data=cuerpo, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            detalle = e.read().decode("utf-8", "replace")[:500]
            raise ErrorMeta(f"{metodo} {ruta}: HTTP {e.code} {detalle}") from None

    # Instagram: se crea un "contenedor", se espera a que Meta procese la
    # imagen y recién ahí se publica.
    def _ig_contenedor(self, **datos) -> str:
        return self._llamar("POST", f"{self.ig_id}/media", datos)["id"]

    def _ig_esperar(self, cid: str, intentos: int = 60) -> None:
        for _ in range(intentos):
            estado = self._llamar("GET", cid, {"fields": "status_code"}).get("status_code")
            if estado == "FINISHED":
                return
            if estado in ("ERROR", "EXPIRED"):
                raise ErrorMeta(f"Instagram no pudo procesar {cid}: {estado}")
            time.sleep(5)
        raise ErrorMeta(f"Instagram tardó demasiado en procesar {cid}")

    def _ig_publicar(self, cid: str) -> str:
        self._ig_esperar(cid)
        return self._llamar("POST", f"{self.ig_id}/media_publish", {"creation_id": cid})["id"]

    def ig_ya_publicado(self, texto: str) -> str | None:
        """Id de un post reciente de la cuenta con el mismo comienzo de texto.

        Red de seguridad contra duplicados: el 26/11/2026 se perdió
        publicado.json y el carrusel salió dos veces; una semana después
        Instagram empezó a bloquear los carruseles. Es una sola consulta.
        """
        cabeza = (texto or "").strip().splitlines()[0:1]
        if not cabeza:
            return None
        r = self._llamar("GET", f"{self.ig_id}/media", {"fields": "caption", "limit": "8"})
        for m in r.get("data") or []:
            if (m.get("caption") or "").strip().splitlines()[0:1] == cabeza:
                return m.get("id")
        return None

    def ig_carrusel(self, imagenes: list[str], texto: str) -> str:
        hijos = [self._ig_contenedor(image_url=u, is_carousel_item="true") for u in imagenes[:10]]
        for h in hijos:
            self._ig_esperar(h)
        cid = self._ig_contenedor(media_type="CAROUSEL", children=",".join(hijos), caption=texto)
        return self._ig_publicar(cid)

    def ig_reel(self, video: str, texto: str) -> str:
        cid = self._ig_contenedor(media_type="REELS", video_url=video, caption=texto,
                                  share_to_feed="true")
        return self._ig_publicar(cid)

    def fb_reel(self, video: str, texto: str, local: Path | None = None) -> str:
        """Reel en la página: se abre la subida, se mandan los bytes y se publica.

        Se suben los bytes del video y no su URL: si se le pasa el link
        (header file_url), Facebook lo baja con el robot meta-externalagent y
        el robots.txt que Cloudflare administra en movete.info lo bloquea
        (HTTP 422 "Restricted by robots.txt"). Instagram baja con otro robot y
        no tiene ese problema.
        """
        datos_video = _bytes_del_video(video, local)
        tp = self.token_pagina()
        inicio = self._llamar("POST", f"{self.page_id}/video_reels", {"upload_phase": "start"}, tp)
        vid = inicio["video_id"]
        req = urllib.request.Request(
            inicio.get("upload_url") or f"https://rupload.facebook.com/video-upload/{self.version}/{vid}",
            data=datos_video, method="POST",
            headers={"Authorization": f"OAuth {tp}", "offset": "0",
                     "file_size": str(len(datos_video)),
                     "Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                r.read()
        except urllib.error.HTTPError as e:
            raise ErrorMeta(f"subida del Reel a Facebook: HTTP {e.code} "
                            f"{e.read().decode('utf-8', 'replace')[:300]}") from None
        self._llamar("POST", f"{self.page_id}/video_reels",
                     {"upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED",
                      "description": texto}, tp)
        return vid

    def ig_historia(self, imagen: str) -> str:
        return self._ig_publicar(self._ig_contenedor(media_type="STORIES", image_url=imagen))

    # Facebook: varias fotos sin publicar y un post que las junta.
    def fb_album(self, imagenes: list[str], texto: str) -> str:
        tp = self.token_pagina()
        fotos = [self._llamar("POST", f"{self.page_id}/photos",
                              {"url": u, "published": "false"}, tp)["id"] for u in imagenes]
        datos = {"message": texto}
        for i, fid in enumerate(fotos):
            datos[f"attached_media[{i}]"] = json.dumps({"media_fbid": fid})
        return self._llamar("POST", f"{self.page_id}/feed", datos, tp)["id"]

    def fb_foto(self, imagen: str, texto: str) -> str:
        r = self._llamar("POST", f"{self.page_id}/photos", {"url": imagen, "caption": texto},
                         self.token_pagina())
        return r.get("post_id") or r["id"]


def _bytes_del_video(video: str, local: Path | None) -> bytes:
    """El video del Reel: del checkout si está, si no se baja de movete.info."""
    if local and local.is_file():
        return local.read_bytes()
    req = urllib.request.Request(video, headers={"User-Agent": "MoVeTe/1.0 (+https://movete.info)"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.read()
    except (urllib.error.URLError, TimeoutError) as e:
        raise ErrorMeta(f"No se pudo leer el video del Reel ({video}): {e}") from None


def esperar_publicadas(urls: list[str], minutos: int = 15) -> None:
    """Meta baja las imágenes desde movete.info: tienen que estar en línea.

    Recién commiteadas, Cloudflare tarda un par de minutos en desplegarlas.
    """
    limite = time.time() + minutos * 60
    pendientes = list(urls)
    while pendientes:
        url = pendientes[0]
        try:
            req = urllib.request.Request(url, method="HEAD",
                                         headers={"User-Agent": "MoVeTe/1.0 (+https://movete.info)"})
            with urllib.request.urlopen(req, timeout=20) as r:
                tipo = r.headers.get("Content-Type", "")
                if r.status == 200 and ("image" in tipo or "video" in tipo):
                    pendientes.pop(0)
                    continue
        except (urllib.error.URLError, TimeoutError):
            pass
        if time.time() > limite:
            raise ErrorMeta(f"La imagen no está en línea todavía: {url}")
        time.sleep(20)


HORA_DESDE, HORA_HASTA = 8, 23  # se publica entre las 08:00 y las 22:59 (Argentina)


def dentro_de_horario(ahora: datetime) -> bool:
    return HORA_DESDE <= ahora.hour < HORA_HASTA


def tareas_de_hoy(manifest: dict, hoy: date) -> list[tuple[str, dict]]:
    """Lo de Instagram que más riesgo tiene de bloqueo (el carrusel) va al
    final: si Instagram lo frena, lo demás ya salió."""
    tareas = []
    carrusel = manifest.get("carrusel")
    reel = manifest.get("reel")
    historia = manifest.get("historias", {}).get(hoy.isoformat())
    if historia:
        tareas += [("ig_historia", historia), ("fb_dia", historia)]
    if reel and reel.get("publicar") == hoy.isoformat():
        tareas += [("ig_reel", reel), ("fb_reel", reel)]
    if carrusel and carrusel.get("publicar") == hoy.isoformat():
        tareas += [("fb_carrusel", carrusel), ("ig_carrusel", carrusel)]
    return tareas


# Instagram: "Se bloqueó la acción" (code 4 / subcode 2207051) o "temporalmente
# bloqueado" (368). Reintentar sobre un bloqueo lo alarga: no se insiste.
_BLOQUEOS = ('"error_subcode":2207051', '"code":368', '"code":4,')
PAUSA_IG_DIAS = 6          # tras un bloqueo, nada de feed en IG por casi una semana
FEED_IG = {"ig_carrusel", "ig_reel"}


def es_bloqueo(msg: str) -> bool:
    return any(b in msg for b in _BLOQUEOS)


def pausa_ig_hasta(redes: Path) -> date | None:
    """La pausa más lejana anotada en los publicado.json de las últimas ediciones."""
    fechas = []
    for f in sorted(redes.glob("*/publicado.json"))[-2:]:
        try:
            v = json.loads(f.read_text("utf-8")).get("_ig_pausa_hasta")
            if v:
                fechas.append(date.fromisoformat(v))
        except Exception:  # noqa: BLE001
            pass
    return max(fechas) if fechas else None


def _alertar(msg: str) -> None:
    print(f"[redes] {msg}", file=sys.stderr)
    ruta = os.environ.get("MOVETE_ALERTA", "").strip()
    if ruta:
        with open(ruta, "a", encoding="utf-8") as f:
            f.write(f"Redes: {msg}\n")


def main() -> int:
    ap = argparse.ArgumentParser(description="Publica las piezas de MoVeTe en IG y Facebook")
    ap.add_argument("--redes", default="../Movete-info/redes")
    ap.add_argument("--hoy", default=None, help="AAAA-MM-DD (por defecto, hoy en Argentina)")
    ap.add_argument("--dry-run", action="store_true", help="Muestra qué publicaría, sin publicar")
    args = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    ahora = datetime.now(ZONA)
    # De madrugada no se publica: GitHub dispara tarde sus cron (26/11/2026:
    # el de las 18:43 del miercoles corrio a las 00:46 del jueves y salieron
    # el carrusel y el Reel a esa hora). Lo pendiente sale en la corrida de
    # las 08:43.
    if not args.hoy and not dentro_de_horario(ahora):
        print(f"[redes] Son las {ahora:%H:%M} en Argentina: de madrugada no se publica.")
        return 0
    hoy = date.fromisoformat(args.hoy) if args.hoy else ahora.date()
    carpeta = Path(args.redes) / jueves_de_edicion(hoy).isoformat()
    ruta_manifest = carpeta / "manifest.json"
    if not ruta_manifest.exists():
        print(f"[redes] No hay piezas para la edición de esta semana ({ruta_manifest}). Nada que publicar.")
        return 0
    manifest = json.loads(ruta_manifest.read_text("utf-8"))
    ruta_estado = carpeta / "publicado.json"
    estado = json.loads(ruta_estado.read_text("utf-8")) if ruta_estado.exists() else {}
    hechas = estado.setdefault(hoy.isoformat(), {})

    tareas = [(n, d) for n, d in tareas_de_hoy(manifest, hoy) if n not in hechas]
    if not tareas:
        print("[redes] Nada pendiente para hoy.")
        return 0
    if args.dry_run:
        for nombre, datos in tareas:
            print(f"--- {nombre} ---")
            print(json.dumps(datos, ensure_ascii=False, indent=1)[:1500])
        return 0

    token = os.environ.get("META_TOKEN", "").strip()
    page_id = os.environ.get("META_PAGE_ID", "").strip()
    ig_id = os.environ.get("META_IG_ID", "").strip()
    if not (token and page_id):
        print("[redes] Faltan META_TOKEN / META_PAGE_ID: redes apagadas, no se publica.")
        return 0
    if not ig_id:
        # Instagram apagado (10/12/2026: IG bloqueaba el carrusel por límite de
        # actividad). Sin META_IG_ID se publica solo en Facebook.
        tareas = [(n, d) for n, d in tareas if not n.startswith("ig_")]
        print("[redes] Sin META_IG_ID: Instagram apagado, se publica solo en Facebook.")
        if not tareas:
            return 0
    meta = Meta(token, page_id, ig_id, os.environ.get("GRAPH_VERSION", "v23.0").strip() or "v23.0")

    pausa = pausa_ig_hasta(Path(args.redes))
    feed_ig_hecho = False  # a lo sumo una pieza de feed en IG por corrida
    errores = 0
    for nombre, datos in tareas:
        if nombre in FEED_IG:
            if pausa and hoy <= pausa:
                print(f"[redes] {nombre}: Instagram en pausa hasta {pausa} por un bloqueo; no se intenta.")
                continue
            if feed_ig_hecho:
                print(f"[redes] {nombre}: queda para la próxima corrida (de a un post por vez en IG).")
                continue
        try:
            archivos = datos.get("imagenes") or [datos.get("imagen") or datos["video"]]
            esperar_publicadas(archivos)
            if nombre in FEED_IG and (previo := meta.ig_ya_publicado(datos["instagram"])):
                hechas[nombre] = previo
                print(f"[redes] {nombre}: ya estaba en Instagram ({previo}), no se repite")
                continue
            if nombre == "ig_carrusel":
                pid = meta.ig_carrusel(archivos, datos["instagram"])
            elif nombre == "fb_carrusel":
                pid = meta.fb_album(archivos, datos["facebook"])
            elif nombre == "ig_reel":
                pid = meta.ig_reel(datos["video"], datos["instagram"])
            elif nombre == "fb_reel":
                pid = meta.fb_reel(datos["video"], datos["facebook"],
                                   carpeta / Path(urllib.parse.urlparse(datos["video"]).path).name)
            elif nombre == "ig_historia":
                pid = meta.ig_historia(datos["imagen"])
            else:
                pid = meta.fb_foto(datos["imagen"], datos["facebook"])
            hechas[nombre] = pid
            if nombre in FEED_IG:
                feed_ig_hecho = True
            print(f"[redes] {nombre}: publicado ({pid})")
        except ErrorMeta as e:
            if nombre.startswith("ig_") and es_bloqueo(str(e)):
                # No se reintenta hoy, y el feed de IG queda en pausa unos días.
                hechas[nombre] = f"omitido: Instagram bloqueó la acción ({hoy})"
                pausa = hoy + timedelta(days=PAUSA_IG_DIAS)
                estado["_ig_pausa_hasta"] = pausa.isoformat()
                _alertar(f"Instagram bloqueó {nombre}; feed de IG en pausa hasta {pausa}")
            else:
                errores += 1
                _alertar(f"{nombre} falló: {e}")
        # Se guarda después de cada una: si algo se cae a mitad, lo publicado no se repite.
        ruta_estado.write_text(json.dumps(estado, ensure_ascii=False, indent=1), "utf-8")
    return 1 if errores else 0

if __name__ == "__main__":
    sys.exit(main())
