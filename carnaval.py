"""Corsos y festejos barriales de Carnaval de La Plata, por año.

/en-vivo/carnaval/ muestra el cronograma del año en curso si está cargado; si
todavía no salió, muestra el último como referencia, siempre con el año a la
vista. En 2026 se conoció recién en la semana previa, por tandas.

Para cargar un año nuevo: sumar la clave con sus festejos y fuentes. Cada
festejo es (nombre, dónde, barrio, [(fecha ISO, hora), ...]). Solo lo que
publicó una fuente; el barrio queda vacío si las fuentes no coinciden.
"""

CORSOS = {
    2026: {
        "fuentes": [
            ("El Día, 4/2/2026", "https://www.eldia.com/nota/2026-2-4-13-29-0-la-plata-se-pone-en-modo-carnaval-dia-por-dia-el-cronograma-de-la-fiesta-en-los-barrios-la-ciudad"),
            ("El Día, 11/2/2026", "https://www.eldia.com/nota/2026-2-11-13-20-0-barrio-por-barrio-los-25-festejos-de-carnaval-en-la-plata-que-arrancan-este-jueves-la-ciudad"),
            ("El Editor Platense, 20/2/2026", "https://eleditorplatense.com/portada/continua-el-carnaval-los-barrios-la-plata-el-cronograma-este-fin-semana-n0ce14eaa-a968-45ce-b0aa-96b313c88744"),
        ],
        "festejos": [
            ("Desfile de Carnaval", "17 y 71", "Meridiano V", [("2026-02-16", "16:00"), ("2026-02-17", "16:00")]),
            ("Carnaval 17 y 53", "17 y 53", "Casco urbano", [("2026-02-15", "19:00"), ("2026-02-16", "19:00")]),
            ("Carnaval Bicicletero", "40 y 117", "Casco urbano", [("2026-02-15", "17:00")]),
            ("Carnaval en Club", "35 N° 1170 entre 18 y 19", "Casco urbano", [("2026-02-16", "17:00")]),
            ("Florece el Barrio en Carnaval", "1 y 38, Plaza Alsina", "Casco urbano", [("2026-02-21", "17:00")]),
            ("Carnaval de Todos", "466 y 5", "City Bell", [("2026-02-14", "20:00")]),
            ("Ofa para la Comunidad", "419 entre 5 y 6", "Villa Elisa", [("2026-02-14", "19:00")]),
            ("Corsos Gorina", "133 y 485", "Gorina", [("2026-02-14", "18:00"), ("2026-02-15", "18:00"),
                                                      ("2026-02-20", "18:00"), ("2026-02-21", "18:00")]),
            ("Carnaval de la Familia El Rincón", "443 bis y 138", "El Rincón", [("2026-02-14", "19:00"), ("2026-02-17", "19:00")]),
            ("Carnaval en Arturo Seguí", "148 entre 414 bis y 415", "Arturo Seguí", [("2026-02-21", "17:00")]),
            ("Carnaval de Bolivia", "20 y 525", "Tolosa", [("2026-02-08", "12:00")]),
            ("Aniversario de Lonjas 932", "9 entre 527 y 528", "Tolosa", [("2026-02-21", "18:00")]),
            ("La Escuelita", "524 y 140", "San Carlos", [("2026-02-14", "20:00")]),
            ("Carnaval en la esquina", "131 y 68", "Los Hornos", [("2026-02-21", "16:00")]),
            ("Carnaval Popular Olmense", "200 entre 39 y 40", "Olmos", [("2026-02-15", "19:00")]),
            ("Carnaval Barrio Nuevo", "186 entre 517 y 518", "Melchor Romero", [("2026-02-15", "19:00")]),
            ("Carnaval de zona oeste", "525 entre 175 y 177", "Melchor Romero", [("2026-02-22", "18:00")]),
            ("Carnavales de Abasto", "211 entre 522 y 523", "Abasto", [("2026-02-16", "19:00")]),
            ("Carnaval de La Hermosura", "Colectora de Ruta 11 entre 641 y 642", "Arana", [("2026-02-16", "19:00")]),
        ],
    },
}
