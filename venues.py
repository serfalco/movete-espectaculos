"""Venues masivos — lista blanca de lugares de miles de personas.

Un evento en uno de estos venues va al bloque "Lo que se viene" y tiene
página permanente propia. El resto va solo a la edición semanal.

El match se hace por alias normalizados, porque los scrapers traen nombres
sucios y variados ("Estadio UNO", "UNO de Estudiantes", etc.).

OJO: Estadio UNO (Estudiantes) y Estadio Único (provincial) son DISTINTOS.
"""
import re
import unicodedata

# Cada venue masivo: clave canónica → (nombre lindo, lista de alias)
VENUES_MASIVOS = {
    'teatro_argentino': (
        'Teatro Argentino de La Plata',
        ['teatro argentino', 'argentino la plata', 'teatro arg'],
    ),
    'hipodromo': (
        'Hipódromo de La Plata',
        ['hipodromo', 'hipodromo la plata', 'hipodromo de la plata'],
    ),
    'atenas': (
        'Estadio Atenas',
        ['atenas', 'estadio atenas', 'club atenas'],
    ),
    'estadio_uno': (
        'Estadio UNO',  # Estudiantes de La Plata (EDLP)
        ['estadio uno', 'uno de estudiantes', 'jorge luis hirschi',
         'estadio jorge luis hirschi', 'uno edlp', 'estadio de estudiantes'],
    ),
    'estadio_unico': (
        'Estadio Único Diego Maradona',  # provincial, distinto de UNO
        ['estadio unico', 'unico', 'diego armando maradona',
         'estadio diego maradona', 'ciudad de la plata', 'estadio ciudad de la plata',
         'estadio unico diego maradona'],
    ),
}


# Direcciones confirmadas para enriquecer las tarjetas de la cartelera. Los
# alias absorben las variantes de mayusculas y nombres que traen las fuentes.
#
# Cuarto elemento opcional: (lat, lng). Geocodificadas una sola vez con
# Nominatim/OSM el 21/11/2026; solo se cargaron las que coincidían en calle y
# número, o en nombre y calle. Las dudosas quedan sin coordenadas hasta que
# Tres las confirme: nunca se inventa una coordenada. Una sala sin
# coordenadas sale igual en la lista del mapa, sin pin.
#
# 13/12/2026, a pedido de Tres ("tenés todas las direcciones"): las que
# Nominatim no encontraba se ubicaron con las esquinas de sus calles en OSM
# (movete-mapa/herramientas/esquinas.py). "X y Y" es la esquina; "X entre A y
# B", la mitad de la cuadra. Las de calle y número, interpolando entre las
# direcciones cargadas en OSM (movete-mapa/herramientas/numeros.py). Llevan el
# comentario "Aproximada".
VENUES_DIRECCIONES = {
    'area_chica': (
        'Área Chica', 'Boulevard 83 N° 403, La Plata', ['area chica'],
        # Aproximada: extrapolada desde Boulevard 83 N° 200 y N° 248 de OSM (no hay números más altos cargados) (13/12/2026).
        (-34.895938, -57.965020),
    ),
    'los_hornos_1103': (
        'Los Hornos', 'Av. 66 y 173, Los Hornos, La Plata',
        ['av 66 y 173 los hornos', '66 y 173 los hornos'],
        # Aproximada: esquina 66 y 173, esquinas de OSM (13/12/2026).
        (-34.988162, -58.003017),
    ),
    'casa_hereje': (
        'Casa Hereje', 'Calle 40 N° 973, La Plata', ['casa hereje'],
        (-34.914294, -57.967582),
    ),
    'centro_viejo_almacen': (
        'Centro Cultural Viejo Almacén El Obrero',
        'Av. 13 N° 1900 esquina 71, La Plata',
        ['centro cultural viejo almacen el obrero', 'viejo almacen el obrero'],
        (-34.935574, -57.935211),
    ),
    'colibri': (
        'Colibrí Arte y Cultura', 'Diagonal 77 N° 444, La Plata',
        ['colibri arte y cultura'],
        # Aproximada: interpolada entre Diagonal 77 N° 354 y N° 468 de OSM (13/12/2026).
        (-34.910486, -57.951647),
    ),
    'escenario_40': (
        'Escenario 40', 'Calle 40 N° 1180, La Plata', ['escenario 40'],
        (-34.918186, -57.971590),
    ),
    'espacio_44': (
        'Espacio 44', 'Av. 44 N° 496 entre 4 y 5, La Plata',
        ['espacio 44', 'teatro espacio 44'],
        # Nominatim, 13/12/2026: casa Avenida 44 N° 496 en OSM, way/303805309.
        (-34.908753, -57.952935),
    ),
    'espacio_medusa': (
        'Espacio Medusa', 'Calle 55 N° 780 entre 10 y 11, La Plata',
        ['espacio medusa', 'medusa la plata'],
        (-34.920669, -57.950009),
    ),
    'la_merceria': (
        'La Mercería Teatro', 'Calle 1 N° 210, La Plata',
        ['la merceria teatro', 'merceria teatro'],
        # Aproximada: Calle 1 N° 210 = cuadra 36-37 (La Maga, N° 177, está en 35-36), desde las esquinas de OSM (13/12/2026).
        (-34.898448, -57.958171),
    ),
    'la_chicharra': (
        'Galpón de La Grieta y Biblioteca Popular La Chicharra',
        'Calle 71 N° 1138 esquina 18, La Plata',
        [
            'galpon de la grieta y biblioteca popular la chicharra',
            'galpon de la grieta',
            'biblioteca popular la chicharra',
            'la chicharra',
        ],
        (-34.940304, -57.940053),
    ),
    'sala_420': (
        'Sala 420', 'Calle 42 N° 571 entre 6 y 7, La Plata', ['sala 420'],
        (-34.908349, -57.957018),
    ),
    'teatro_abierto': (
        'Teatro Abierto', 'Calle 38 N° 1263 entre 20 y 21, La Plata',
        ['teatro abierto'],
        # Aproximada: mitad de la cuadra de 38 entre 20 y 21, esquinas de OSM (13/12/2026).
        (-34.918295, -57.976000),
    ),
    'teatro_argentino': (
        'Teatro Argentino de La Plata', 'Av. 51 entre 9 y 10, La Plata',
        ['teatro argentino', 'teatro argentino la plata'],
        (-34.918160, -57.950989),
    ),
    'teatro_discepolo': (
        'Teatro Armando Discépolo', 'Calle 12 entre 62 y 63, La Plata',
        ['teatro armando discepolo', 'armando discepolo'],
        # Aproximada: mitad de la cuadra de 12 entre 62 y 63, esquinas de OSM (13/12/2026).
        (-34.927673, -57.943803),
    ),
    'teatro_coliseo': (
        'Teatro Coliseo Podestá', 'Calle 10 entre 46 y 47, La Plata',
        ['teatro coliseo podesta', 'teatro y museo coliseo podesta', 'coliseo podesta'],
        (-34.915681, -57.955622),
    ),
    'teatro_el_escape': (
        'Teatro El Escape', 'Calle 44 N° 1443 entre 23 y 24, La Plata',
        ['teatro el escape', 'el escape'],
        # Aproximada: mitad de la cuadra de 44 entre 23 y 24, esquinas de OSM (13/12/2026).
        (-34.926124, -57.972206),
    ),
    'teatro_la_lechuza': (
        'Teatro La Lechuza', 'Calle 58 entre 10 y 11, La Plata',
        ['teatro la lechuza', 'la lechuza teatro'],
        # Aproximada: mitad de la cuadra de 58 entre 10 y 11, esquinas de OSM (13/12/2026).
        (-34.922522, -57.947365),
    ),
    'teatro_metro': (
        'Teatro Metro', 'Calle 4 N° 978 entre 51 y 53, La Plata',
        ['teatro metro'],
        (-34.912942, -57.945254),
    ),
    # Complejo donde está Teatro Metro; sus otras salas (Sala A, Sala C,
    # Auditorio Charly García) llegan como "<sala> - Casa Metro". Dirección
    # del Instagram oficial @casametrolp (18/11/2026).
    'casa_metro': (
        'Casa Metro', 'Calle 4 N° 978 entre 51 y 53, La Plata',
        ['casa metro'],
        (-34.912942, -57.945254),
    ),
    # Dirección confirmada por Tres (18/11/2026).
    'dynamo_teatro': (
        'Dynamo Teatro', 'Calle 17 N° 1754 esquina 68, La Plata',
        ['dynamo teatro', 'dynamo'],
        (-34.937092, -57.942481),
    ),
    # Dirección confirmada por Tres (18/11/2026).
    'puerta_b': (
        'Puerta B', 'Av. Montevideo N° 1609 esquina 18, primer piso, Berisso',
        ['puerta b'],
        # Aproximada: esquina Av. Montevideo y 18, Berisso (dato de Tres), de OSM (14/12/2026).
        (-34.872391, -57.874329),
    ),
    # planomato.com y la planilla de GPT coinciden (18/11/2026).
    'el_teatro_bar': (
        'El Teatro Bar', 'Calle 43 N° 632 e/ 7 y 8, La Plata',
        ['el teatro bar'],
        (-34.910500, -57.957024),
    ),
    'teatro_opera': (
        'Teatro Ópera La Plata', 'Calle 58 entre 10 y 11, La Plata',
        ['teatro opera', 'teatro opera la plata'],
        # Nominatim, 13/12/2026: "El opera" en OSM, node/11278546169.
        (-34.922530, -57.947158),
    ),
    'telon_negro': (
        'Telón Negro Teatro', 'Calle 13 entre 32 y 33, La Plata',
        ['telon negro teatro', 'telon negro'],
        # Aproximada: mitad de la cuadra de 13 entre 32 y 33, esquinas de OSM (13/12/2026).
        (-34.906623, -57.974500),
    ),
    'tres_empanadas': (
        'Tres Empanadas Comedia',
        'Calle 43 N° 1349 esquina 22, La Plata',
        [
            'tres empanadas comedia',
            'tres empanadas',
        ],
        (-34.923728, -57.971826),
    ),
    # El show fijo de los viernes. Algunas fuentes lo nombran por el show y no
    # por la sala; mantiene su nombre propio pero comparte la direccion de la sala.
    'sociedad_platense_stand_up': (
        'Sociedad Platense de Stand Up',
        'Calle 43 N° 1349 esquina 22, La Plata',
        ['sociedad platense de stand up'],
        (-34.923728, -57.971826),
    ),
    # Salas de cine-club / Espacio INCAA que aparecen en En Vivo. Direcciones
    # tomadas del catalogo real de cine (movete-cine/espacios_cine.json).
    'proyecciones_terrestres': (
        'Cine Club Proyecciones Terrestres',
        'Calle 3 entre 66 y 67, La Plata',
        ['cine club proyecciones terrestres', 'proyecciones terrestres'],
        # Aproximada: mitad de la cuadra de 3 entre 66 y 67, esquinas de OSM (13/12/2026).
        (-34.922666, -57.930075),
    ),
    'cine_ecoselect': (
        'Cine Ecoselect (Espacio INCAA)',
        'Calle 50 N° 1200 (Centro Cultural Islas Malvinas), La Plata',
        ['cine ecoselect espacio incaa', 'cine ecoselect', 'ecoselect', 'cine eco select'],
        (-34.926024, -57.961839),
    ),
    'cine_select': (
        'Cine Select (Espacio INCAA)',
        'Calle 50 entre 6 y 7 (Pasaje Dardo Rocha), La Plata',
        ['cine select espacio incaa', 'cine select', 'select espacio incaa'],
        # Funciona dentro del Pasaje Dardo Rocha: mismas coordenadas (13/12/2026).
        (-34.914031, -57.949549),
    ),
    'ciie': (
        'Centro de Capacitación, Información e Investigación Educativa (CIIE)',
        'Calle 57 N° 670 entre 8 y 9, La Plata',
        ['centro de capacitacion informacion e investigacion educativa', 'ciie'],
        (-34.919899, -57.946122),
    ),
    'jubilados_abogados': (
        'Asociación de Jubilados y Pensionados (Caja de Abogados)',
        'Av. 13 N° 831/833, piso 6, La Plata',
        ['asociacion de jubilados y pensionados', 'caja de abogados',
         'jubilados de la caja de abogados'],
        # Aproximada: interpolada entre Av. 13 N° 801 y N° 849 de OSM (13/12/2026).
        (-34.919803, -57.956970),
    ),
    # City Bell (Gran La Plata). Direccion tomada de la data real de Eventbrite.
    'teatro_camara_city_bell': (
        'Teatro de Cámara de City Bell',
        'Diagonal 4 (Urquiza) N° 347, City Bell, La Plata',
        ['teatro de camara de city bell', 'teatro de camara city bell'],
        # Nominatim, 13/12/2026: el teatro en OSM, node/1325983195.
        (-34.866342, -58.053117),
    ),
    # --- Salas chicas / under: direcciones investigadas y confirmadas ---
    'la_ferreteria': (
        'Teatro Bar Cultural La Ferretería', 'Calle 57 N° 827 e/ 11 y 12, La Plata',
        ['teatro bar cultural la ferreteria', 'la ferreteria bar cultural', 'la ferreteria'],
        (-34.922684, -57.949383),
    ),
    'ciudad_de_gatos': (
        'Ciudad de Gatos', 'Calle 71 N° 1099, La Plata',
        ['ciudad de gatos'],
        # Nominatim, 13/12/2026: el bar "Ciudad de Gatos" en OSM, node/8236585821 (71 esquina 17).
        (-34.938528, -57.940564),
    ),
    'rene_favaloro': (
        'Teatro René Favaloro', 'Calle 67 e/ 116 y 117, La Plata',
        ['teatro rene favaloro', 'multiespacio cultural rene favaloro', 'rene favaloro'],
        (-34.918607, -57.924364),
    ),
    'dardo_rocha': (
        'Centro Cultural Pasaje Dardo Rocha', 'Calle 50 e/ 6 y 7, La Plata',
        ['centro cultural pasaje dardo rocha', 'pasaje dardo rocha'],
        (-34.914031, -57.949549),
    ),
    'islas_malvinas': (
        'Centro Cultural Islas Malvinas', 'Calle 50 N° 1200 (esq. 19), La Plata',
        ['centro cultural y de la memoria islas malvinas', 'centro cultural islas malvinas', 'islas malvinas'],
        (-34.926753, -57.961962),
    ),
    'meridiano_v': (
        'Meridiano V', 'Av. 71 y 17, La Plata',
        ['meridiano v', 'estacion provincial'],
        # El edificio de la Estación Provincial en OSM (way/200509603), el
        # mismo punto que usa movete-mapa/lugares.py (13/12/2026).
        (-34.939734, -57.939053),
    ),
    'casa_unclan': (
        'Casa Unclan', 'Calle 5 N° 1512 e/ 63 y 64, La Plata',
        ['club cultural casa unclan', 'casa unclan'],
        (-34.921680, -57.935750),
    ),
    'casa_pulsar': (
        'Casa Pulsar', 'Calle 58 N° 512, La Plata',
        ['casa pulsar'],
        (-34.917686, -57.941912),
    ),
    'pena_bellas_artes': (
        'Peña de las Bellas Artes', 'Calle 49 N° 879, La Plata',
        ['la pena de las bellas artes', 'pena de las bellas artes', 'pena bellas artes'],
        (-34.919424, -57.956121),
    ),
    'museo_almafuerte': (
        'Museo Almafuerte', 'Av. 66 N° 530, La Plata',
        ['museo almafuerte'],
        (-34.924552, -57.932947),
    ),
    'republica_ninos': (
        'República de los Niños', 'Camino General Belgrano y 501, Manuel B. Gonnet, La Plata',
        ['republica de los ninos'],
        (-34.885220, -58.019254),
    ),
    'museo_ciencias': (
        'Museo de Ciencias Naturales de La Plata', 'Paseo del Bosque s/n (Av. 60 y 122), La Plata',
        ['museo de ciencias naturales de la plata', 'museo de ciencias naturales', 'museo de la plata'],
        (-34.908993, -57.935457),
    ),
    'centro_arte_unlp': (
        'Centro de Arte UNLP', 'Calle 48 N° 575 e/ 6 y 7 (Edificio Karakachoff), La Plata',
        ['centro de arte unlp', 'centro de arte de la unlp'],
        (-34.913012, -57.950726),
    ),
    'observatorio_planetario': (
        'Observatorio / Planetario de La Plata', 'Paseo del Bosque s/n, La Plata',
        ['observatorio de la plata', 'museo de astronomia y geofisica', 'planetario'],
        (-34.909257, -57.932257),
    ),
    'jardin_botanico': (
        'Jardín Botánico del Parque Saavedra', 'Parque Saavedra, Calle 66 y 13, La Plata',
        ['jardin botanico del parque saavedra', 'jardin botanico del parque saavedra de la plata'],
        # Aproximada: centro del Parque Saavedra en OSM, way/336735927 (13/12/2026).
        (-34.932103, -57.939837),
    ),
    'espacio_satelite': (
        'Espacio Satélite', 'Calle 6 N° 1030 e/ 53 y 54, La Plata',
        ['espacio satelite'],
        (-34.915478, -57.946380),
    ),
    'refugio_62': (
        'Refugio 62', 'Calle 10 esquina 62, La Plata',
        ['refugio 62'],
        # Aproximada: esquina 10 y 62, esquinas de OSM (13/12/2026).
        (-34.925418, -57.942336),
    ),
    'desafinado_club': (
        'Desafinado Club', 'Diagonal 93 N° 52, City Bell, La Plata',
        ['desafinado club', 'desafinado'],
        # Aproximada: Diagonal 93 N° 81, City Bell, de OSM (el más cercano a N° 52) (13/12/2026).
        (-34.867310, -58.042186),
    ),
    'asoc_jubilados_abogados': (
        'Asociación de Jubilados y Pensionados (Caja de Abogados)',
        'Av. 13 N° 831/833, piso 6, La Plata',
        ['asociacion de jubilados y pensionados de la caja de prevision social para abogados'],
        # Aproximada: interpolada entre Av. 13 N° 801 y N° 849 de OSM (13/12/2026).
        (-34.919803, -57.956970),
    ),
    'la_maga': (
        'La Maga Club de Arte', 'Calle 1 N° 177 e/ 35 y 36, La Plata',
        ['la maga club de arte', 'la maga'],
        # Aproximada: mitad de la cuadra de 1 entre 35 y 36, esquinas de OSM (13/12/2026).
        (-34.897896, -57.958776),
    ),
    'altillo_del_sur': (
        'Teatro El Altillo del Sur', 'Calle 1 N° 1693 casi esq. 67, La Plata',
        ['teatro el altillo del sur', 'el altillo del sur'],
        # Aproximada: esquina 1 y 67, esquinas de OSM (13/12/2026).
        (-34.921208, -57.927385),
    ),
    # --- Aportadas por Tres (conocimiento local) ---
    'guajira_bar': (
        'Guajira Bar', 'Calle 49 N° 484 e/ 4 y 5, La Plata',
        ['guajira bar', 'guajira'],
        (-34.912156, -57.947941),
    ),
    'teatro_la_nonna': (
        'Teatro La Nonna', 'Calle 47 N° 395 (esq. 3), La Plata',
        ['teatro la nonna', 'la nonna'],
        (-34.909124, -57.947893),
    ),
    'esquina_america': (
        'Esquina América', 'Calle 71 y 18, La Plata',
        ['esquina america'],
        (-34.940367, -57.940396),
    ),
    'pura_vida': (
        'Pura Vida', 'Diagonal 78 N° 733 e/ 8 y 61, La Plata',
        ['pura vida'],
        # Aproximada: mitad de la cuadra de Diagonal 78 entre 8 y 61, esquinas de OSM (13/12/2026).
        (-34.922770, -57.941806),
    ),
    'lazuli': (
        'Lázuli Espacio Cultural', 'Calle 62 N° 468 e/ 4 y 5, La Plata',
        ['lazuli espacio cultural', 'lazuli'],
        (-34.920133, -57.936464),
    ),
    'la_culturosa': (
        'La Culturosa', 'Calle 8 N° 1092 e/ 54 y 55, La Plata',
        ['la culturosa'],
        (-34.918077, -57.947603),
    ),
    'teatro_unlp_mediza': (
        'Teatro UNLP y Biblioteca Popular Teatral "Alberto Mediza"',
        'Calle 10 N° 1076 e/ 54 y 55, La Plata',
        ['teatro unlp y biblioteca popular teatral', 'teatro unlp', 'teatro de la unlp',
         'alberto mediza'],
        (-34.919706, -57.949736),
    ),
    # --- Exportadas desde MoVeTe-venues ---
    'estudio_71': (
        'Estudio 71', 'Calle 71 N° 576, La Plata',
        ['estudio 71', 'estudio7 1'],
        (-34.929745, -57.928470),
    ),
    'entre_pueblos': (
        'Entre Pueblos', 'Calle 13C N° 372 entre 472 y 473, City Bell, La Plata',
        ['entre pueblos', 'entrepueblos', 'entrepueblos citybell'],
        # Aproximada: mitad de la cuadra de 13c entre 472 y 473 (dato de Tres), esquinas de OSM (14/12/2026).
        (-34.868549, -58.044828),
    ),
    'ruda': (
        'RUDA Red Ultrapotente de Amistad', 'Calle 70 N° 1136, La Plata',
        ['ruda', 'red ultrapotente de amistad', 'ruda red ultrapotente de amistad'],
        (-34.939373, -57.941092),
    ),
    'espacio_sudaka': (
        'Espacio Sudaka', 'Av. 7 N° 1789, La Plata',
        ['espacio sudaka', 'sudaka'],
        (-34.928397, -57.931736),
    ),
    'comunidad_raices': (
        'Comunidad Raíces - FM Raíces Rock', 'Calle 139 entre 40 y 41, La Plata',
        ['comunidad raices', 'comunidad raices lp', 'fm raices rock', 'raices rock'],
        # Aproximada: mitad de la cuadra de 139 entre 40 y 41, esquinas de OSM (13/12/2026).
        (-34.938129, -57.992577),
    ),
    'la_hormiguera': (
        'Espacio Cultural La Hormiguera', 'Calle 8 entre 61 y 62, La Plata',
        ['espacio cultural la hormiguera', 'la hormiguera', 'la hormiguera espacio'],
        # Aproximada: mitad de la cuadra de 8 entre 61 y 62, esquinas de OSM (13/12/2026).
        (-34.923147, -57.940891),
    ),
    'espacio_live': (
        'Espacio Live', 'Calle 56 N° 685, La Plata',
        ['espacio live', 'espacio live la plata'],
        (-34.919417, -57.947396),
    ),
    'tcb_berisso': (
        'TCB - Teatro Comunitario de Berisso', 'Nueva York y Marsella N° 4711 (esquina 2 y 169), Berisso',
        ['tcb', 'teatro comunitario de berisso', 'tcb berisso'],
        # Aproximada: esquina 2 y 169, Berisso (dato de Tres), de OSM (14/12/2026).
        (-34.862130, -57.890530),
    ),

    # --- Sumados el 15/09/2026 -------------------------------------------
    # Salian sin address en el JSON-LD (12 de 40 eventos de la edicion del
    # 10/09). Direcciones buscadas una por una y confirmadas por Tres.
    'rayuela': (
        'Rayuela Libros',
        'Plaza Italia N° 187, entre Av. 44 y Diag. 77, La Plata',
        ['rayuela', 'rayuela libros'],
        # Aproximada: Plaza Italia N° 167 de OSM, a 20 números (13/12/2026).
        (-34.910937, -57.954271),
    ),
    'blondie_cultural': (
        'Blondie Cultural',
        'Calle 11 entre 54 y 55, La Plata',
        ['blondie cultural', 'blondie'],
        # Aproximada: mitad de la cuadra de 11 entre 54 y 55, esquinas de OSM (13/12/2026).
        (-34.920760, -57.950881),
    ),
    'comunidad_ferroviaria': (
        'Comunidad Ferroviaria',
        'Calle 3 y 526, Tolosa, La Plata',
        ['comunidad ferroviaria', 'club comunidad ferroviaria'],
        # Aproximada: esquina 3 y 526, esquinas de OSM (13/12/2026).
        (-34.891762, -57.971617),
    ),
    'la_macacha': (
        'La Macacha Centro Cultural',
        'Calle 69 N° 1545, entre 25 y 26, La Plata',
        ['la macacha', 'macacha', 'la macacha casa cultural',
         'centro cultural la macacha'],
        (-34.946132, -57.950802),
    ),
    'azulunala': (
        'Azulunala',
        'Calle 69 N° 864, entre 12 y 13, La Plata',
        ['azulunala'],
        (-34.933524, -57.936706),
    ),
    'distrito_arte_cultura': (
        'Distrito de Arte y Cultura',
        'Calle 46 entre 19 y 20, La Plata',
        ['distrito de arte y cultura', 'distrito arte y cultura'],
        # Aproximada: mitad de la cuadra de 46 entre 19 y 20, esquinas de OSM (13/12/2026).
        (-34.924081, -57.965914),
    ),
    'casa_suiza': (
        'Casa Suiza',
        'Calle 2 N° 621, entre 44 y 45, La Plata',
        ['casa suiza'],
        (-34.906475, -57.949697),
    ),
    'biblioteca_mafalda': (
        'Biblioteca Popular Mafalda y Libertad',
        'Diagonal 145 y 414 bis, Arturo Seguí, La Plata',
        ['biblioteca popular mafalda y libertad', 'biblioteca mafalda',
         'mafalda y libertad'],
        (-34.888353, -58.128022),
    ),
    'la_salamanca': (
        'La Salamanca Centro de Cultura y Peña',
        'Calle 5 N° 1422, entre 61 y 62, La Plata',
        ['la salamanca', 'la salamanca centro de cultura y pena'],
        (-34.920172, -57.937821),
    ),
    'doble_t': (
        'Espacio Doble-T',
        'Calle 34 N° 1618, entre 27 y 28, La Plata',
        ['espacio doble t', 'doble t'],
        (-34.921368, -57.987487),
    ),
    'el_tiatrito': (
        'El Tiatrito Espacio Cultural',
        'Calle 134 entre 531 y 32 (N° 21), La Plata',
        ['el tiatrito', 'tiatrito', 'el tiatrito espacio cultural'],
        # Aproximada: interpolada entre Calle 134 N° 1 y N° 49 de OSM (13/12/2026).
        (-34.926681, -57.996621),
    ),
    'la_compostera': (
        'La Compostera',
        'Calle 60 N° 647, esquina 8, La Plata',
        ['la compostera'],
        (-34.921777, -57.942685),
    ),
    # Salas nuevas de la pasada del 15/12/2026. Coordenadas de OpenStreetMap
    # (búsqueda por nombre en Overpass o Nominatim por calle y número),
    # corridas desde GitHub Actions.
    'el_medio_aljibe': (
        'El Medio Aljibe', 'Calle 11 N° 1674, entre 66 y 67, La Plata',
        ['medio aljibe'],
        (-34.930062, -57.938294),   # OSM: Centro cultural El Medio Aljibe
    ),
    'crisoles': (
        'Crisoles', 'Av. 1, La Plata',
        ['crisoles'],
        (-34.903154, -57.952112),   # OSM: Crisoles
    ),
    'espacio_crumb': (
        'Espacio Crumb', 'Diagonal 77 N° 313, La Plata',
        ['espacio crumb', 'crumb historietas'],
        (-34.910117, -57.949971),   # OSM: Crumb Historietas
    ),
    'club_deportivo_villa_elisa': (
        'Club Deportivo Villa Elisa', 'Villa Elisa, La Plata',
        ['club deportivo villa elisa'],
        (-34.852308, -58.0857),     # OSM: Club Deportivo Villa Elisa
    ),
    'parque_civico_berisso': (
        'Parque Cívico de Berisso', 'Av. Montevideo y 10, Berisso',
        ['parque civico'],
        (-34.867758, -57.883388),   # OSM: Parque cívico
    ),
    'raices_del_dawson': (
        'Raíces del Dawson', 'Nueva York y Marsella, Berisso',
        ['raices del dawson'],
        (-34.862130, -57.890530),   # misma esquina que TCB (2 y 169)
    ),
    'casa_jiron': (
        'Casa Jirón', 'Calle 59 N° 886, La Plata',
        ['casa jiron'],
        (-34.925372, -57.948451),   # Nominatim: Calle 59 886
    ),
    'basilica_sagrado_corazon': (
        'Basílica del Sagrado Corazón de Jesús', 'Diagonal 73 N° 1397, La Plata',
        ['basilica del sagrado corazon'],
        (-34.920627, -57.946053),   # OSM: Basílica Sagrado Corazón de Jesús
    ),
    'parda': (
        'Parda', 'Calle 18 N° 1862, entre 70 y 71, La Plata',
        ['parda cerveza', 'parda'],
        (-34.939774, -57.941158),   # Nominatim: Calle 18 1862 (dato de Tres)
    ),
    # Direcciones que pasó Tres el 15/12/2026; coordenadas de Nominatim por
    # calle y número, desde GitHub Actions.
    'pampa_cultural': ('Pampa Cultural', 'Calle 11 N° 1434, La Plata', ['pampa cultural'],
                       (-34.925948, -57.943722)),
    'sala_301130': ('Sala 30.11.30', 'Av. 1 N° 407, La Plata', ['30 11 30', '301130'],
                    (-34.901972, -57.953548)),
    'cc_buena_vista': ('Centro Cultural Buena Vista', 'Av. 51 N° 1177, La Plata',
                       ['centro cultural buena vista', 'cc buena vista'], (-34.926025, -57.960967)),
    'centro_gallego': ('Centro Gallego de La Plata', 'Calle 42 N° 373, La Plata', ['centro gallego'],
                       (-34.904730, -57.952980)),
    'progresista_la_loma': ('Centro de Fomento Progresista de La Loma (Espacio Belgrano)',
                            'Calle 35 N° 1170, La Plata',
                            ['progresista de la loma', 'espacio belgrano'], (-34.913796, -57.977135)),
    'rabieta': ('Rabieta', 'Av. 53 N° 704, La Plata', ['rabieta'], (-34.918323, -57.949918)),
    'calle_uno': ('Calle UNO, Casa de Cultura', 'Av. 1 N° 236, La Plata', ['calle uno'],
                  (-34.898795, -57.957315)),
    'cine_teatro_brandsen': ('Cine Teatro Municipal de Brandsen', 'Bv. Sáenz Peña N° 601, Brandsen',
                             ['brandsen cine teatro', 'cine teatro municipal de brandsen']),
    # Sin pin: Brandsen queda fuera del mapa de Gran La Plata.
    'corner_el_bar': ('Corner El Bar', 'Calle 3 N° 1189, La Plata', ['corner el bar'],
                      (-34.914689, -57.940936)),
    'celci': ('CELCI (Asociación Pugliese)', 'Calle 62 N° 238, entre 115 y 116, La Plata',
              ['celci', 'asociacion pugliese'], (-34.915810, -57.931710)),
    'teatro_misericordia': ('Teatro del Colegio Nuestra Señora de la Misericordia', 'Calle 4 N° 374, La Plata',
                            ['colegio nuestra senora de la misericordia', 'teatro de la misericordia'],
                            (-34.903974, -57.957272)),
    # Esquinas de OSM (Overpass, 15/12/2026), direcciones de Tres.
    'espacio_beirut': ('Espacio Beirut', 'Calle 5 N° 1600, esquina 65, La Plata', ['espacio beirut'],
                       (-34.923223, -57.933830)),
    'pasillo_9': ('Pasillo 9', 'Calle 9 entre 59 y Diagonal 73, La Plata', ['pasillo 9'],
                  (-34.921522, -57.945328)),   # Aproximada: mitad de cuadra
    'mush_room': ('Mush Room', 'Diagonal 80 N° 767, entre 2 y 3, La Plata', ['mush room'],
                  (-34.907785, -57.948947)),   # Aproximada: mitad de cuadra
    'plaza_moreno': (
        'Plaza Moreno', 'Calle 12 y 51, La Plata',
        ['plaza moreno'],
        (-34.921364, -57.954492),   # el mismo punto de movete-mapa/puntos_partida.py
    ),
    # Buscadas en la web el 16/12/2026 (Google: Instagram/sitio de cada lugar).
    # Coordenadas: esquinas de OSM (Overpass); "entre A y B" = mitad de cuadra (aproximada).
    'compinche': ('Compinche', 'Calle 1 entre 56 y 57, La Plata', ['compinche'], (-34.912594, -57.93906)),   # flyer del lugar
    'casa_tomada': ('Casa Tomada Wine House', 'Calle 11 N° 569, entre 43 y 44, La Plata',
                    ['casa tomada wine house', 'casa tomada wine'], (-34.914033, -57.95994)),
    'ateneo_nk': ('Ateneo Néstor Kirchner', 'Calle 8 esquina 42, La Plata',
                  ['ateneo nestor kirchner'], (-34.90995, -57.958584)),
    'estacion_circunvalacion': ('Centro Cultural Estación Circunvalación', 'Calle 12 y 72, La Plata',
                                ['estacion circunvalacion'], (-34.935865, -57.932781)),
    'bunker': ('Búnker Refugio de Sabores', 'Calle 5 N° 759, entre 47 y 48, La Plata',
               ['bunker refugio de sabores', 'bunker platense'], (-34.911518, -57.94963)),
    'ravello': ('Ravello Jardín', 'Calle 9 N° 1161, entre 56 y 57, La Plata', ['ravello jardin', 'ravello'], (-34.920105, -57.947214)),
    'hazana': ('Hazaña Bar de Barrio', 'Calle 6 N° 1489, esquina 63, La Plata', ['hazana bar de barrio', 'hazana bar'], (-34.922454, -57.937095)),
    # Dirección según APreViDe (mseg.gba.gov.ar, 23/12/2026). Sin pin todavía.
    'estadio_uno_dir': ('Estadio UNO', 'Calle 1 y 55, La Plata',
                        ['estadio uno', 'estadio jorge luis hirschi', 'uno de estudiantes']),
    # Songkick y Shazam coinciden (23/12/2026). Sin pin todavía.
    'estadio_atenas_dir': ('Estadio Atenas', 'Av. 13 N° 1259, La Plata', ['estadio atenas', 'club atenas']),
    # La Nación, guía de accesos de Los Piojos (13/12/2024). Sin pin todavía.
    'estadio_unico_dir': ('Estadio Único Diego Maradona', 'Av. 25 y Av. 32, La Plata',
                          ['estadio unico', 'estadio unico diego maradona', 'estadio diego maradona',
                           'estadio ciudad de la plata']),
    'hipodromo_lp': ('Hipódromo de La Plata', 'Av. 44 y 115, La Plata', ['hipodromo de la plata', 'hipodromo la plata'], (-34.904136, -57.948054)),
    'catedral': ('Catedral de La Plata', 'Calle 14 N° 950, entre 51 y 53, La Plata',
                 ['catedral de la plata', 'museo eclesiastico catedral'], (-34.9223, -57.955557)),
    # Genda (agendalaplata.ar) del Club de Lectura Silenciosa; sin pin hasta ubicar la esquina 42 y 9 en OSM.
    'cuarto_propio': ('Cuarto Propio Libros', 'Calle 42 entre 8 y 9, La Plata', ['cuarto propio libros', 'cuarto propio']),
}


def _normalizar(texto: str) -> str:
    """Pasa a minúsculas, saca tildes y colapsa espacios."""
    texto = texto.lower().strip()
    texto = unicodedata.normalize('NFKD', texto)
    texto = ''.join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r'[^a-z0-9 ]', ' ', texto)
    return re.sub(r'\s+', ' ', texto).strip()


def venue_masivo(lugar: str):
    """Si el lugar es un venue masivo, devuelve (clave, nombre_lindo).
    Si no, devuelve None.

    OJO con el orden: 'estadio unico' contiene 'unico', y 'estadio uno'
    NO debe matchear con 'unico'. Por eso comparamos alias completos
    como palabras, no como substring suelto.
    """
    norm = _normalizar(lugar)
    if not norm:
        return None

    for clave, (nombre, alias) in VENUES_MASIVOS.items():
        for a in alias:
            a_norm = _normalizar(a)
            # match por palabra/frase completa, con límites
            if re.search(rf'(^|\s){re.escape(a_norm)}(\s|$)', norm):
                return (clave, nombre)
    return None


def venue_info(lugar: str) -> dict:
    """Devuelve nombre canonico, direccion confirmada y coordenadas de un lugar.

    'lat' y 'lng' son None si la sala todavia no tiene coordenadas confirmadas.
    """
    original = str(lugar or '').strip() or 'La Plata'
    norm = _normalizar(original)
    for nombre, direccion, alias, *resto in VENUES_DIRECCIONES.values():
        for candidato in alias:
            alias_norm = _normalizar(candidato)
            if re.search(rf'(^|\s){re.escape(alias_norm)}(\s|$)', norm):
                lat, lng = resto[0] if resto else (None, None)
                return {'nombre': nombre, 'direccion': direccion,
                        'lat': lat, 'lng': lng}
    return {'nombre': original, 'direccion': '', 'lat': None, 'lng': None}


VENUES_INSTAGRAM = {
    # Verificadas a mano en Instagram (10/11/2026); los posts de redes las arroban.
    'casa-suiza': '@casasuizalp',
    'centro-cultural-islas-malvinas': '@cc.islasmalvinas',
    'escenario-40': '@escenario40',
    'la-merceria-teatro': '@lamerceriateatro',
    'teatro-argentino-de-la-plata': '@teatro_argentino',
    'teatro-coliseo-podesta': '@tcoliseopodesta',
    'teatro-el-escape': '@teatroescape',
    'teatro-la-nonna': '@teatrolanonna_oficial',
    'teatro-metro': '@teatrometrolaplata',
    'teatro-opera-la-plata': '@operalaplata',
    'teatro-rene-favaloro': '@teatro.renefavaloro',
    'casa-hereje': '@casahereje',
    'comunidad-raices-fm-raices-rock': '@comunidadraices.lp',
    'entre-pueblos': '@entrepueblos_citybell',
    'espacio-cultural-la-hormiguera': '@lahormiguera_espacio',
    'espacio-live': '@espaciolivelaplata',
    'espacio-sudaka': '@espaciosudaka_',
    'estudio-71': '@estudio7.1',
    'ruda-red-ultrapotente-de-amistad': '@redultrapotentedeamistad',
    'tcb-teatro-comunitario-de-berisso': '@tcberisso',
    'tres-empanadas-comedia': '@tresempanadascomedia',
    'sociedad-platense-de-stand-up': '@tresempanadascomedia',
}


# Web oficial de las salas grandes: es lo que la gente busca junto con
# "cartelera" y lo que Google espera ver enlazado desde una página de sala.
VENUES_WEB = {
    'teatro-argentino-de-la-plata': 'https://teatroargentino.gba.gob.ar/',
    'teatro-coliseo-podesta': 'https://coliseopodesta.laplata.gob.ar/cartelera',
    'teatro-opera-la-plata': 'https://operalp.com.ar/',
    'teatro-metro': 'https://www.teatrometrolp.com.ar/entradas/cartelera/',
    'tres-empanadas-comedia': 'https://tresempanadas.com.ar/reservas/',
    'sociedad-platense-de-stand-up': 'https://tresempanadas.com.ar/reservas/',
}


# Imagen por defecto de una sala: se usa SOLO cuando el evento no trae afiche
# propio de la fuente. Cualquier sala puede tener una (foto de fachada o de
# escenario, horizontal, sin fechas); vive en Movete-info/assets/images/salas/.
VENUES_IMAGEN = {
    'tres-empanadas-comedia': 'https://movete.info/assets/images/salas/tres-empanadas-comedia.webp',
    'sociedad-platense-de-stand-up': 'https://movete.info/assets/images/salas/tres-empanadas-comedia.webp',
}


def venue_imagen(slug: str) -> str:
    """Imagen por defecto de una sala (o '' si no tiene), por slug."""
    return VENUES_IMAGEN.get(slug, '')


# Qué es cada lugar, en una o dos frases: lo que alguien que no lo conoce
# quiere saber y no sale de nuestra agenda. Solo datos con fuente (al lado);
# nada de precios, servicios ni líneas de micro, que cambian.
VENUES_SOBRE = {
    # es/en.wikipedia.org/wiki/Teatro_Argentino_de_La_Plata
    'teatro-argentino-de-la-plata': (
        'Es el gran teatro público de la Provincia en la ciudad, con ópera, ballet y conciertos. '
        'El edificio original abrió en 1890 y se incendió en 1977; el actual se inauguró en 1999. '
        'Tiene dos salas: la Alberto Ginastera, la principal, y la Astor Piazzolla, más chica. '
        'Fijate en tu entrada cuál te toca.'),
    # normas.gba.gob.ar/documentos/x6v5AS4x.html
    'teatro-coliseo-podesta': (
        'Es el teatro municipal de La Plata. Se inauguró el 19 de noviembre de 1886 como Politeama '
        'Olimpo y tomó el nombre Coliseo Podestá después de la remodelación de 1920.'),
    # minutouno.com (ago/2017) y nuestras propias fichas (MUMART, Cine Select)
    'centro-cultural-pasaje-dardo-rocha': (
        'Es un centro cultural municipal en un edificio que abrió en 1883 como estación de trenes. '
        'Adentro funcionan también el Cine Select y los museos de arte MACLA y MUMART.'),
    # argentina.gob.ar/node/376858 y La Nación 13/12/2024
    'estadio-unico-diego-maradona': (
        'Es el estadio de la Provincia, también llamado Estadio Ciudad de La Plata: el lugar de los '
        'recitales más masivos. No es el mismo que el Estadio UNO, que es el de Estudiantes.'),
    # mseg.gba.gov.ar/areas/aprevide/clubes.html
    'estadio-uno': (
        'Es la cancha de Estudiantes de La Plata, Jorge Luis Hirschi. No es el mismo que el Estadio '
        'Único, que queda en 25 y 32.'),
    # operalp.com.ar/historia
    'teatro-opera-la-plata': (
        'Es una sala para unas 800 personas. Abrió en 1952 como Cine Teatro Ópera, fue escenario del '
        'rock platense desde fines de los 60 y funcionó solo como cine entre 1993 y 2000. Hoy se dedica '
        'sobre todo a recitales.'),
    # eldia.com 27/3/2018
    'teatro-metro': (
        'Es un teatro privado para unas 800 personas, inaugurado en abril de 2018 frente al '
        'Polideportivo de Gimnasia.'),
    # 0221.com.ar n92792 (junio de 2024)
    'casa-suiza': (
        'Es la sede de la Sociedad Suiza de Socorros Mutuos Helvetia, fundada en 1886, en una casa de '
        'los primeros años de la ciudad. Tiene un salón con recitales y servicio de comida.'),
    # teatrina.com/salas/teatro-rene-favaloro; es.wikipedia.org/wiki/Anfiteatro_René_Favaloro
    'teatro-rene-favaloro': (
        'Es una sala de música y teatro abierta en diciembre de 2020 y vinculada a una cooperativa de '
        'trabajo cultural. No es el Anfiteatro René Favaloro, que está al aire libre en el Paseo del '
        'Bosque, frente a la cancha de Gimnasia.'),
    # indiehoy.com/lugares/ciudad-de-gatos
    'ciudad-de-gatos': (
        'Es un espacio cultural independiente, de formato íntimo, con recitales, fiestas y ferias. '
        'Suenan sobre todo bandas nuevas de rock alternativo, indie y psicodelia.'),
    # indiehoy.com/lugares/centro-cultural-islas-malvinas
    'centro-cultural-islas-malvinas': (
        'Es un centro cultural municipal inaugurado en 1998 en el antiguo Casino de Oficiales del '
        'Regimiento 7 de Infantería, un edificio de 1917. Tiene salas de exposiciones y auditorio, '
        'dentro de la plaza.'),
    # recursosculturales.com/barrio-meridiano-v-archivo-memoria
    'meridiano-v': (
        'Es el barrio que creció alrededor de la estación del Ferrocarril Provincial, que funcionó entre '
        '1910 y 1977. Los vecinos recuperaron el edificio, donde hoy está el Centro Cultural Estación '
        'Provincial.'),
    # argentina.gob.ar/node/413936
    'republica-de-los-ninos': (
        'Es un parque temático inaugurado en 1951, con edificios a escala de chicos de diez años, lago y '
        'plazas. Es Monumento Histórico Nacional.'),
    # agro.unlp.edu.ar/node/2922
    'centro-de-arte-unlp': (
        'Es el centro de arte de la Universidad Nacional de La Plata, en el Edificio Karakachoff. Tiene '
        'salas de exposición, un auditorio chico, un microcine y un espacio para espectáculos.'),
    # en.wikipedia.org/wiki/Cathedral_of_La_Plata
    'catedral-de-la-plata': (
        'Es una catedral neogótica de ladrillo a la vista. La piedra fundamental es de 1884 y las torres, '
        'de 112 metros, se terminaron recién en 1999.'),
    # en.wikipedia.org/wiki/La_Plata_Museum
    'museo-de-ciencias-naturales-de-la-plata': (
        'Es el museo de ciencias naturales de la Universidad, inaugurado en 1888 y armado a partir de las '
        'colecciones de Francisco Moreno. Se ven fósiles, animales, arqueología y una sala egipcia.'),
    # datos de Tres (26/12/2026); realpolitik.com.ar/nota/71306 (12 años en marzo de 2026)
    'guajira-bar': (
        'Es un bar y espacio cultural abierto en 2014, con recitales, fiestas y stand up. Por su '
        'escenario pasan muchas bandas emergentes. Tiene cocina.'),
    # datos de Tres (26/12/2026); alternativa.ar/espacio5932-escenario40; essapp.coop
    'escenario-40': (
        'Es una sala de teatro independiente a cargo del actor, dramaturgo y director Rodrigo Mauregui. '
        'Además de las funciones, tiene talleres de teatro.'),
    # datos de Tres (26/12/2026); 0221.com.ar/begum n126136
    'teatro-la-nonna': (
        'Es un teatro independiente que Leo Ringer abrió el 16 de noviembre de 1991 en una casona de '
        '1884. La sala principal es para 200 personas y hay otras más chicas. Tiene obras para chicos y '
        'para adultos, y escuela de teatro.'),
}


# Salas que cerraron para siempre: su página lo dice, en vez de invitar a
# volver la semana que viene. slug -> (aviso, fuente).
VENUES_CERRADAS = {
    'casa-unclan': (
        'Casa Unclan cerró el 20 de diciembre de 2026, después de 12 años. En el lugar arranca otro proyecto, Comunidad Unclan.',
        'https://www.0221.com.ar/la-plata/cierra-el-centro-cultural-casa-unclan-12-anos-actividades-la-plata-n134734'),
}


def venue_sobre(slug: str) -> str:
    """Descripción con fuente de una sala (o '' si no la tenemos), por slug."""
    return VENUES_SOBRE.get(slug, '')


def venue_cerrada(slug: str):
    """(aviso, fuente) si la sala cerró definitivamente; None si no."""
    return VENUES_CERRADAS.get(slug)


def venue_web(slug: str) -> str:
    """Web oficial de una sala (o '' si no la tenemos), por slug."""
    return VENUES_WEB.get(slug, '')


def venue_instagram(slug: str) -> str:
    """Handle de Instagram de una sala (o '' si no tiene), por slug."""
    return VENUES_INSTAGRAM.get(slug, '')


def venue_slug(nombre: str) -> str:
    """Slug SEO-friendly y estable a partir del nombre canonico de una sala.

    'Teatro Coliseo Podestá' -> 'teatro-coliseo-podesta'
    """
    return re.sub(r'\s+', '-', _normalizar(nombre)).strip('-')


def venue_canonico(lugar: str):
    """Identidad canonica de una sala para armar su pagina propia.

    Devuelve dict {slug, nombre, direccion, masivo, lat, lng} si la sala esta
    en el catalogo (masiva o con direccion confirmada); None si no la
    reconocemos (no vale la pena una pagina para un lugar suelto o generico
    como 'La Plata'). lat/lng son None si no hay coordenadas confirmadas.
    """
    vm = venue_masivo(lugar)
    if vm:
        _clave, nombre = vm
        # Un masivo puede estar tambien en VENUES_DIRECCIONES (Teatro
        # Argentino): su dirección y sus coordenadas confirmadas valen igual.
        # Hasta dic/2026 la dirección se devolvía vacía y las páginas más
        # buscadas (Argentino, Hipódromo) no decían dónde quedaban.
        info = venue_info(lugar)
        return {'slug': venue_slug(nombre), 'nombre': nombre,
                'direccion': info['direccion'], 'masivo': True,
                'lat': info['lat'], 'lng': info['lng']}
    info = venue_info(lugar)
    if info['direccion']:
        return {'slug': venue_slug(info['nombre']), 'nombre': info['nombre'],
                'direccion': info['direccion'], 'masivo': False,
                'lat': info['lat'], 'lng': info['lng']}
    return None
