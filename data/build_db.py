"""
Genera la base de datos SINTÉTICA `tienda.db` (tienda en línea colombiana, 2024-2025).

Todos los datos son inventados con una semilla fija: no hay información de
personas reales. El script es determinista, así que cualquiera que lo ejecute
obtiene exactamente la misma base y los mismos resultados de evaluación.

Además de la estacionalidad normal (noviembre/diciembre), se "plantan"
anomalías conocidas para poder evaluar si el agente las detecta:

  A1. Agosto 2024 (días 10-20): caída del canal 'app' (falla de la aplicación).
  A2. Marzo 2025: pico de pedidos en Cali (campaña local) ~3x lo normal.
  A3. 15 pedidos atípicos con cantidades enormes de Electrónica (posible fraude).
  A4. Junio 2025: la tasa de devoluciones de Electrónica se dispara.

Uso:  python data/build_db.py            -> crea data/tienda.db
"""
from __future__ import annotations

import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

SEED = 42
DB_PATH = Path(__file__).resolve().parent / "tienda.db"

NOMBRES = ["Ana", "Luis", "María", "Carlos", "Laura", "Andrés", "Camila", "Juan", "Valentina",
           "Santiago", "Daniela", "Felipe", "Sofía", "Mateo", "Isabella", "Sebastián", "Paula",
           "Nicolás", "Mariana", "David", "Natalia", "Alejandro", "Juliana", "Diego", "Sara"]
APELLIDOS = ["Gómez", "Rodríguez", "Martínez", "López", "García", "Hernández", "Pérez", "Sánchez",
             "Ramírez", "Torres", "Díaz", "Vargas", "Moreno", "Rojas", "Castro", "Ortiz", "Jiménez",
             "Muñoz", "Restrepo", "Ospina", "Cardona", "Mejía", "Quintero", "Valencia"]
# (ciudad, departamento, peso de población aproximado)
CIUDADES = [("Bogotá", "Cundinamarca", 30), ("Medellín", "Antioquia", 16), ("Cali", "Valle del Cauca", 12),
            ("Barranquilla", "Atlántico", 8), ("Cartagena", "Bolívar", 6), ("Bucaramanga", "Santander", 5),
            ("Pereira", "Risaralda", 4), ("Manizales", "Caldas", 3), ("Cúcuta", "Norte de Santander", 4),
            ("Ibagué", "Tolima", 3), ("Santa Marta", "Magdalena", 3), ("Pasto", "Nariño", 2),
            ("Villavicencio", "Meta", 2), ("Armenia", "Quindío", 2)]
SEGMENTOS = [("estándar", 70), ("premium", 20), ("empresarial", 10)]

# categoría -> lista de (producto, precio COP)
CATALOGO = {
    "Electrónica": [("Audífonos inalámbricos", 189000), ("Smartwatch", 459000), ("Parlante Bluetooth", 239000),
                    ("Tablet 10 pulgadas", 1150000), ("Cargador rápido USB-C", 79000), ("Portátil 14 pulgadas", 2890000),
                    ("Mouse inalámbrico", 69000), ("Teclado mecánico", 289000)],
    "Hogar": [("Juego de sábanas", 149000), ("Lámpara de mesa", 99000), ("Set de ollas", 389000),
              ("Cafetera", 259000), ("Licuadora", 219000), ("Almohada viscoelástica", 129000), ("Toallas x4", 89000)],
    "Ropa": [("Camiseta básica", 45000), ("Jean clásico", 139000), ("Chaqueta impermeable", 249000),
             ("Tenis deportivos", 299000), ("Sudadera", 119000), ("Vestido casual", 159000), ("Medias x6", 39000)],
    "Deportes": [("Balón de fútbol", 89000), ("Mat de yoga", 79000), ("Mancuernas 5 kg", 129000),
                 ("Bicicleta de ruta", 1890000), ("Termo deportivo", 59000), ("Raqueta de tenis", 349000)],
    "Libros": [("Novela best seller", 59000), ("Libro de cocina", 89000), ("Guía de programación", 129000),
               ("Cómic", 45000), ("Libro infantil", 39000), ("Enciclopedia juvenil", 199000)],
    "Belleza": [("Crema hidratante", 69000), ("Perfume", 289000), ("Secador de pelo", 179000),
                ("Kit de maquillaje", 149000), ("Protector solar", 59000), ("Shampoo orgánico", 42000)],
    "Juguetes": [("Bloques de construcción", 159000), ("Muñeca", 89000), ("Carro a control remoto", 199000),
                 ("Rompecabezas 1000 piezas", 69000), ("Juego de mesa", 119000), ("Peluche", 49000)],
    "Mascotas": [("Concentrado perro 8 kg", 139000), ("Arena para gato", 49000), ("Cama para mascota", 119000),
                 ("Juguete mordedor", 29000), ("Correa retráctil", 69000)],
}
# margen bruto típico por categoría (costo = precio * (1 - margen))
MARGEN = {"Electrónica": 0.18, "Hogar": 0.35, "Ropa": 0.50, "Deportes": 0.30, "Libros": 0.25,
          "Belleza": 0.55, "Juguetes": 0.40, "Mascotas": 0.28}

CANALES = [("web", 50), ("app", 35), ("tienda", 15)]
PAGOS = [("tarjeta de crédito", 40), ("PSE", 30), ("contraentrega", 20), ("Nequi", 10)]
INICIO, FIN = date(2024, 1, 1), date(2025, 12, 31)

SCHEMA = """
CREATE TABLE categorias (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL UNIQUE
);
CREATE TABLE productos (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    categoria_id INTEGER NOT NULL REFERENCES categorias(id),
    precio_unitario INTEGER NOT NULL,   -- precio de lista en pesos colombianos (COP)
    costo_unitario INTEGER NOT NULL     -- costo para la tienda en COP
);
CREATE TABLE clientes (
    id INTEGER PRIMARY KEY,
    nombre TEXT NOT NULL,
    ciudad TEXT NOT NULL,
    departamento TEXT NOT NULL,
    segmento TEXT NOT NULL,             -- 'estándar' | 'premium' | 'empresarial'
    fecha_registro TEXT NOT NULL        -- YYYY-MM-DD
);
CREATE TABLE pedidos (
    id INTEGER PRIMARY KEY,
    cliente_id INTEGER NOT NULL REFERENCES clientes(id),
    fecha TEXT NOT NULL,                -- YYYY-MM-DD
    estado TEXT NOT NULL,               -- 'entregado' | 'cancelado' | 'devuelto' | 'en tránsito'
    canal TEXT NOT NULL,                -- 'web' | 'app' | 'tienda'
    metodo_pago TEXT NOT NULL
);
CREATE TABLE detalle_pedidos (
    id INTEGER PRIMARY KEY,
    pedido_id INTEGER NOT NULL REFERENCES pedidos(id),
    producto_id INTEGER NOT NULL REFERENCES productos(id),
    cantidad INTEGER NOT NULL,
    precio_unitario INTEGER NOT NULL,   -- precio cobrado por unidad (COP), antes de descuento
    descuento REAL NOT NULL DEFAULT 0   -- fracción 0..1 aplicada a la línea
);
CREATE INDEX idx_pedidos_fecha ON pedidos(fecha);
CREATE INDEX idx_pedidos_cliente ON pedidos(cliente_id);
CREATE INDEX idx_detalle_pedido ON detalle_pedidos(pedido_id);
"""


def elegir(rng: random.Random, opciones):
    valores, pesos = zip(*opciones)
    return rng.choices(valores, weights=pesos, k=1)[0]


def construir(db_path: Path = DB_PATH) -> Path:
    rng = random.Random(SEED)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA)

    # --- catálogo ---
    prod_por_cat: dict[str, list[tuple[int, int]]] = {}
    pid = 0
    for cid, (cat, items) in enumerate(CATALOGO.items(), start=1):
        con.execute("INSERT INTO categorias VALUES (?, ?)", (cid, cat))
        for nombre, precio in items:
            pid += 1
            costo = int(round(precio * (1 - MARGEN[cat]) * rng.uniform(0.95, 1.05), -2))
            con.execute("INSERT INTO productos VALUES (?,?,?,?,?)", (pid, nombre, cid, precio, costo))
            prod_por_cat.setdefault(cat, []).append((pid, precio))

    # --- clientes ---
    ciudades_pesos = [((c, d), w) for c, d, w in CIUDADES]
    clientes = []
    for cli in range(1, 801):
        nombre = f"{rng.choice(NOMBRES)} {rng.choice(APELLIDOS)}"
        ciudad, depto = elegir(rng, ciudades_pesos)
        seg = elegir(rng, SEGMENTOS)
        reg = INICIO - timedelta(days=365) + timedelta(days=rng.randint(0, 900))
        con.execute("INSERT INTO clientes VALUES (?,?,?,?,?,?)", (cli, nombre, ciudad, depto, seg, reg.isoformat()))
        clientes.append((cli, ciudad, seg, reg))
    clientes_cali = [c for c in clientes if c[1] == "Cali"]

    # --- pedidos ---
    cat_pesos = [("Electrónica", 18), ("Hogar", 15), ("Ropa", 20), ("Deportes", 10), ("Libros", 9),
                 ("Belleza", 12), ("Juguetes", 8), ("Mascotas", 8)]
    ped_id = det_id = 0
    d = INICIO
    while d <= FIN:
        base = 15
        if d.month in (11, 12):
            base *= 1.6                      # temporada alta (normal, no anomalía)
        if d.weekday() >= 5:
            base *= 1.15
        base *= 1 + 0.12 * (d.year - 2024)   # crecimiento anual ~12 %
        n = max(0, int(rng.gauss(base, base * 0.15)))
        extra_cali = int(rng.gauss(14, 3)) if (d.year == 2025 and d.month == 3) else 0  # A2

        for k in range(n + extra_cali):
            if k >= n:
                cli = rng.choice(clientes_cali)
            else:
                cli = rng.choice(clientes)
            canal = elegir(rng, CANALES)
            if d.year == 2024 and d.month == 8 and 10 <= d.day <= 20 and canal == "app":  # A1
                if rng.random() < 0.95:
                    continue
            ped_id += 1
            estado = elegir(rng, [("entregado", 86), ("cancelado", 6), ("devuelto", 5), ("en tránsito", 3)])
            if d >= date(2025, 12, 24):
                estado = elegir(rng, [("entregado", 40), ("en tránsito", 55), ("cancelado", 5)])
            pago = elegir(rng, PAGOS)
            lineas = rng.choices([1, 2, 3, 4], weights=[50, 30, 15, 5])[0]
            hay_electronica = False
            for _ in range(lineas):
                cat = elegir(rng, cat_pesos)
                hay_electronica |= cat == "Electrónica"
                prod, precio = rng.choice(prod_por_cat[cat])
                cant = rng.choices([1, 2, 3, 4, 5], weights=[60, 22, 10, 5, 3])[0]
                desc = rng.choice([0, 0, 0, 0, 0.05, 0.10, 0.15]) if d.month != 11 else rng.choice([0.1, 0.2, 0.3])
                if cli[2] == "empresarial":
                    cant *= rng.choice([1, 2, 3])
                det_id += 1
                con.execute("INSERT INTO detalle_pedidos VALUES (?,?,?,?,?,?)",
                            (det_id, ped_id, prod, cant, precio, desc))
            if d.year == 2025 and d.month == 6 and hay_electronica and estado == "entregado" and rng.random() < 0.35:
                estado = "devuelto"                                                       # A4
            con.execute("INSERT INTO pedidos VALUES (?,?,?,?,?,?)",
                        (ped_id, cli[0], d.isoformat(), estado, canal, pago))
        d += timedelta(days=1)

    # --- A3: pedidos atípicos (posible fraude) ---
    sospechosos = rng.sample([c for c in clientes if c[2] == "estándar"], 3)
    for i in range(15):
        cli = sospechosos[i % 3]
        fecha = date(2025, 9, 1) + timedelta(days=rng.randint(0, 40))
        ped_id += 1
        con.execute("INSERT INTO pedidos VALUES (?,?,?,?,?,?)",
                    (ped_id, cli[0], fecha.isoformat(), "entregado", "web", "tarjeta de crédito"))
        prod, precio = rng.choice([p for p in prod_por_cat["Electrónica"] if p[1] > 400000])
        det_id += 1
        con.execute("INSERT INTO detalle_pedidos VALUES (?,?,?,?,?,?)",
                    (det_id, ped_id, prod, rng.randint(40, 80), precio, 0))

    con.commit()
    con.execute("VACUUM")
    con.close()
    return db_path


if __name__ == "__main__":
    p = construir()
    con = sqlite3.connect(p)
    for t in ["categorias", "productos", "clientes", "pedidos", "detalle_pedidos"]:
        print(f"{t:16s} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]:>7d} filas")
    print(f"Base creada en {p}")
