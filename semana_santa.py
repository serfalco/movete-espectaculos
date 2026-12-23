"""Celebraciones de Semana Santa en la Catedral de La Plata, por año.

/en-vivo/semana-santa/ muestra las del año en curso si están cargadas; si
no, las del último como referencia, siempre con el año a la vista. En 2026 la
Catedral difundió el cronograma una semana antes (27/3).

Cada ítem es (fecha ISO, qué, detalle). Solo lo que publicó una fuente.
"""

CELEBRACIONES = {
    2026: {
        "fuentes": [
            ("0221, 27/3/2026", "https://www.0221.com.ar/la-plata/la-catedral-la-plata-difundio-el-cronograma-completo-celebraciones-semana-santa-n125676"),
            ("La Noticia 1, 3/4/2026", "https://www.lanoticia1.com/noticia/la-plata-vive-el-viernes-santo-con-el-tradicional-via-crucis-por-la-paz-y-una-convocatoria-abierta-a-toda-la-comunidad"),
        ],
        "items": [
            ("2026-03-29", "Domingo de Ramos", "misas con bendición de ramos a las 10, 12, 18 y 20 h"),
            ("2026-04-02", "Jueves Santo", "Misa de la Cena del Señor a las 19:30 h"),
            ("2026-04-03", "Viernes Santo", "visita de las siete iglesias a las 10 h, desde la escalinata de la Catedral; "
                                            "celebración de la Pasión a las 16 h; Vía Crucis por la Paz a las 19 h, "
                                            "desde San Ponciano (5 y 48) hasta la Catedral"),
            ("2026-04-04", "Sábado Santo", "Vigilia Pascual a las 19:30 h"),
            ("2026-04-05", "Domingo de Pascua", "misas a las 10, 12, 18 y 20 h"),
        ],
    },
}
