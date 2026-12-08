import hashlib
import math
import os
import sys
import tkinter as tk

# Paleta de colores estilo Spotify / Dark Neon
NEGRO = "#000000"
PANEL = "#121212"
FONDO = "#181818"
TARJETA = "#242424"
ACTIVO = "#2C2C2C"
HOVER = "#282828"
BORDE = "#2A2A2A"
BLANCO = "#FFFFFF"
GRIS = "#B3B3B3"
VERDE = "#1DB954"
VERDE_HOVER = "#1ED760"
ESMERALDA = "#144B32"
MORADO = "#4B32A8"
AZUL = "#1E4E8C"

FUENTE_UI = "Segoe UI"

_PALETA_BADGES = (
    "#1DB954", "#2E77D0", "#8D67AB", "#E8115B",
    "#148A08", "#D84000", "#509BF5", "#BA5D07",
    "#0D73EC", "#777777"
)


def ruta_recurso(relativa):
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, relativa)


def color_de(texto):
    h = hashlib.md5(str(texto or "").encode("utf-8")).digest()
    return _PALETA_BADGES[h[0] % len(_PALETA_BADGES)]


def fmt(segundos):
    s = max(0, int(segundos or 0))
    return f"{s // 60}:{s % 60:02d}"


def cargar_logo(size=42):
    for nombre in ("icono.png", "icono.ico"):
        ruta = ruta_recurso(nombre)
        if not os.path.exists(ruta):
            continue
        try:
            from PIL import Image, ImageTk
            img = Image.open(ruta).convert("RGBA")
            bbox = img.getbbox()
            if bbox:
                img = img.crop(bbox)
            w, h = img.size
            nuevo_w = max(1, round(size * (w / max(1, h))))
            img = img.resize((nuevo_w, size), Image.LANCZOS)
            return ImageTk.PhotoImage(img)
        except Exception:
            if nombre.endswith(".png"):
                try:
                    raw = tk.PhotoImage(file=ruta)
                    w = raw.width()
                    if w > size * 1.5:
                        factor = max(1, round(w / size))
                        return raw.subsample(factor, factor)
                    return raw
                except Exception:
                    pass
    return None


def _hex_a_rgb(color_hex):
    h = color_hex.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _dist_segmento(x, y, x1, y1, x2, y2):
    vx, vy = x2 - x1, y2 - y1
    l2 = vx * vx + vy * vy
    if l2 <= 0.0:
        return math.hypot(x - x1, y - y1)
    t = max(0.0, min(1.0, ((x - x1) * vx + (y - y1) * vy) / l2))
    return math.hypot(x - (x1 + t * vx), y - (y1 + t * vy))


def _dentro_icono(clave, x, y):
    """Evalúa en espacio normalizado 88x88 el ícono de navegación."""
    if clave == "inicio":
        if 12.0 <= y <= 43.0:
            mitad_techo = 33.0 * ((y - 12.0) / 31.0)
            if abs(x - 44.0) <= mitad_techo:
                return True
        if 21.0 <= x <= 67.0 and 41.0 <= y <= 76.0:
            en_puerta_rect = (37.0 <= x <= 51.0 and 60.0 <= y <= 76.0)
            en_puerta_arco = (y <= 60.0 and ((x - 44.0) ** 2 + (y - 60.0) ** 2) <= 49.0)
            if not (en_puerta_rect or en_puerta_arco):
                return True
        return False

    if clave == "buscar":
        d_centro = (x - 38.0) ** 2 + (y - 38.0) ** 2
        if 16.8 ** 2 <= d_centro <= 24.0 ** 2:
            return True
        ax, ay = 53.5, 53.5
        vx, vy = 21.0, 21.0
        t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / 882.0))
        cx, cy = ax + t * vx, ay + t * vy
        return ((x - cx) ** 2 + (y - cy) ** 2) <= (3.7 ** 2)

    if 16.0 <= y <= 74.0 and (14.0 <= x <= 25.0 or 32.0 <= x <= 43.0):
        return True

    ang = math.radians(16.0)
    ux, uy = math.sin(ang), math.cos(ang)
    nx, ny = math.cos(ang), -math.sin(ang)
    dx, dy = x - 48.5, y - 18.0
    largo = dx * ux + dy * uy
    ancho = dx * nx + dy * ny
    return 0.0 <= largo <= 58.0 and 0.0 <= ancho <= 11.0


def _dentro_icono_descarga(estado, x, y, paso=0):
    """Evalúa en espacio normalizado 88x88 el ícono de descarga."""
    dx, dy = x - 44.0, y - 44.0
    d2 = dx * dx + dy * dy

    if estado == "completado":
        if d2 > 36.0 ** 2:
            return False
        en_check = (
            _dist_segmento(x, y, 28.5, 45.0, 39.5, 55.5) <= 3.3
            or _dist_segmento(x, y, 39.5, 55.5, 60.0, 33.5) <= 3.3
        )
        return not en_check

    en_vastago = (41.3 <= x <= 46.7 and 24.5 <= y <= 49.5)
    en_punta = False
    if 47.5 <= y <= 62.5:
        hw = 14.2 * ((62.5 - y) / 15.0)
        if abs(dx) <= hw:
            en_punta = True

    if estado == "cargando":
        en_arco = False
        if 30.5 ** 2 <= d2 <= 36.0 ** 2:
            ang = math.atan2(dy, dx) % (2.0 * math.pi)
            inicio = paso * (2.0 * math.pi / 8.0)
            rel = (ang - inicio) % (2.0 * math.pi)
            if rel <= 1.45 * math.pi:
                en_arco = True
        return en_arco or en_vastago or en_punta

    en_anillo = (30.5 ** 2 <= d2 <= 36.0 ** 2)
    return en_anillo or en_vastago or en_punta


def _dentro_icono_control(clave, x, y):
    """Evalúa en espacio normalizado 88x88 los botones de la barra de reproducción."""
    if clave in ("play", "pause"):
        if (x - 44.0) ** 2 + (y - 44.0) ** 2 > 41.0 ** 2:
            return False
        if clave == "play":
            if 35.5 <= x <= 60.5:
                hy = 17.5 * ((60.5 - x) / 25.0)
                if abs(y - 44.0) <= hy:
                    return False
            return True
        en_barras = (29.5 <= x <= 38.5 or 49.5 <= x <= 58.5) and 27.0 <= y <= 61.0
        return not en_barras

    if clave in ("next", "prev"):
        px = (88.0 - x) if clave == "prev" else x
        if 22.0 <= px <= 54.0:
            hy = 20.0 * ((54.0 - px) / 32.0)
            if abs(y - 44.0) <= hy:
                return True
        return 57.0 <= px <= 64.0 and 24.0 <= y <= 64.0

    if clave == "shuffle":
        d_sup = min(
            _dist_segmento(x, y, 16.0, 29.0, 33.0, 29.0),
            _dist_segmento(x, y, 33.0, 29.0, 55.0, 59.0),
            _dist_segmento(x, y, 55.0, 59.0, 67.0, 59.0),
        )
        if d_sup <= 3.1:
            return True

        if math.hypot(x - 44.0, y - 44.0) > 6.8:
            d_inf = min(
                _dist_segmento(x, y, 16.0, 59.0, 33.0, 59.0),
                _dist_segmento(x, y, 33.0, 59.0, 55.0, 29.0),
                _dist_segmento(x, y, 55.0, 29.0, 67.0, 29.0),
            )
            if d_inf <= 3.1:
                return True

        if 63.0 <= x <= 74.5:
            hy = 9.0 * ((74.5 - x) / 11.5)
            if abs(y - 29.0) <= hy or abs(y - 59.0) <= hy:
                return True
        return False

    if clave in ("repeat", "repeat_one"):
        qx = abs(x - 44.0) - 14.0
        qy = abs(y - 44.0) - 8.0
        sd = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - 10.0
        en_bucle = abs(sd) <= 2.9

        if en_bucle:
            if (58.0 < x <= 69.0 and y < 35.0) or (19.0 <= x < 30.0 and y > 53.0):
                en_bucle = False

        flecha_sup = False
        if 52.0 <= x <= 63.5:
            hy = 8.5 * ((63.5 - x) / 11.5)
            if abs(y - 26.0) <= hy:
                flecha_sup = True

        flecha_inf = False
        if 24.5 <= x <= 36.0:
            hy = 8.5 * ((x - 24.5) / 11.5)
            if abs(y - 62.0) <= hy:
                flecha_inf = True

        en_uno = False
        if clave == "repeat_one":
            en_uno = (
                (42.0 <= x <= 47.0 and 35.0 <= y <= 53.0)
                or _dist_segmento(x, y, 38.0, 39.0, 44.5, 35.5) <= 2.4
            )

        return en_bucle or flecha_sup or flecha_inf or en_uno

    if clave == "lyrics":
        en_capsula = (
            (35.5 <= x <= 52.5 and 23.0 <= y <= 41.0)
            or ((x - 44.0) ** 2 + (y - 23.0) ** 2 <= 8.5 ** 2)
            or ((x - 44.0) ** 2 + (y - 41.0) ** 2 <= 8.5 ** 2)
        )
        d_cuna = (x - 44.0) ** 2 + (y - 41.0) ** 2
        en_cuna = (y >= 39.0 and 13.5 ** 2 <= d_cuna <= 18.5 ** 2)
        en_pie = (41.5 <= x <= 46.5 and 58.5 <= y <= 70.0)
        en_base = (31.0 <= x <= 57.0 and 68.0 <= y <= 72.5)
        return en_capsula or en_cuna or en_pie or en_base

    if clave in ("vol_on", "vol_mute"):
        en_bocina = (17.0 <= x <= 28.0 and 35.0 <= y <= 53.0) or (
            28.0 <= x <= 43.0 and abs(y - 44.0) <= 9.0 + 11.0 * ((x - 28.0) / 15.0)
        )
        if clave == "vol_on":
            dx, dy = x - 43.0, y - 44.0
            d2 = dx * dx + dy * dy
            en_ondas = False
            if dx > 2.0 and abs(dy) <= dx * 1.05:
                if (10.5 ** 2 <= d2 <= 15.0 ** 2) or (19.5 ** 2 <= d2 <= 24.0 ** 2):
                    en_ondas = True
            return en_bocina or en_ondas

        en_equis = (
            _dist_segmento(x, y, 52.0, 35.5, 69.0, 52.5) <= 2.8
            or _dist_segmento(x, y, 69.0, 35.5, 52.0, 52.5) <= 2.8
        )
        return en_bocina or en_equis

    return False


def _matriz_cobertura(fn_eval, size=22):
    """Supermuestrea 4x4 subpíxeles mapeados exactamente al espacio 88x88."""
    escala = 4
    paso = 88.0 / (size * escala)
    matriz = []
    for py in range(size):
        fila = []
        for px in range(size):
            dentro = 0
            for sy in range(escala):
                y = (py * escala + sy + 0.5) * paso
                for sx in range(escala):
                    x = (px * escala + sx + 0.5) * paso
                    if fn_eval(x, y):
                        dentro += 1
            fila.append(dentro / 16.0)
        matriz.append(fila)
    return matriz


def _renderizar_icono_aa(matriz, color_fg, color_bg):
    size = len(matriz)
    fr, fg, fb = _hex_a_rgb(color_fg)
    br, bg, bb = _hex_a_rgb(color_bg)
    img = tk.PhotoImage(width=size, height=size)
    filas_txt = []
    for fila in matriz:
        pixeles = []
        for cov in fila:
            if cov <= 0.0:
                pixeles.append(color_bg)
            elif cov >= 1.0:
                pixeles.append(color_fg)
            else:
                r = int(br + (fr - br) * cov)
                g = int(bg + (fg - bg) * cov)
                b = int(bb + (fb - bb) * cov)
                pixeles.append(f"#{r:02x}{g:02x}{b:02x}")
        filas_txt.append("{" + " ".join(pixeles) + "}")
    img.put(" ".join(filas_txt))
    return img


def crear_iconos_nav(size=22):
    iconos = {}
    for clave in ("inicio", "buscar", "biblioteca"):
        mat = _matriz_cobertura(lambda x, y, c=clave: _dentro_icono(c, x, y), size=size)
        iconos[clave] = {
            "activo": _renderizar_icono_aa(mat, BLANCO, PANEL),
            "inactivo": _renderizar_icono_aa(mat, GRIS, PANEL),
            "hover": _renderizar_icono_aa(mat, BLANCO, HOVER),
            "tarjeta": _renderizar_icono_aa(mat, GRIS, TARJETA)
        }
    return iconos


def crear_iconos_descarga(size=21):
    mat_disp = _matriz_cobertura(lambda x, y: _dentro_icono_descarga("disponible", x, y), size=size)
    mat_comp = _matriz_cobertura(lambda x, y: _dentro_icono_descarga("completado", x, y), size=size)
    mats_carg = [
        _matriz_cobertura(lambda x, y, p=p: _dentro_icono_descarga("cargando", x, y, p), size=size)
        for p in range(8)
    ]

    iconos = {}
    for bg in (FONDO, HOVER, ACTIVO, NEGRO):
        iconos[bg] = {
            "normal": _renderizar_icono_aa(mat_disp, GRIS, bg),
            "hover": _renderizar_icono_aa(mat_disp, BLANCO, bg),
            "completado": _renderizar_icono_aa(mat_comp, VERDE, bg),
            "cargando": [_renderizar_icono_aa(m, VERDE, bg) for m in mats_carg]
        }
    return iconos


def crear_iconos_controles():
    iconos = {}
    for clave in ("play", "pause"):
        mat = _matriz_cobertura(lambda x, y, c=clave: _dentro_icono_control(c, x, y), size=42)
        iconos[clave] = {
            "normal": _renderizar_icono_aa(mat, BLANCO, NEGRO),
            "hover": _renderizar_icono_aa(mat, VERDE_HOVER, NEGRO),
        }

    for clave in ("prev", "next"):
        mat = _matriz_cobertura(lambda x, y, c=clave: _dentro_icono_control(c, x, y), size=26)
        iconos[clave] = {
            "normal": _renderizar_icono_aa(mat, GRIS, NEGRO),
            "hover": _renderizar_icono_aa(mat, BLANCO, NEGRO),
        }

    for clave in ("shuffle", "repeat", "repeat_one", "lyrics", "vol_on", "vol_mute"):
        mat = _matriz_cobertura(lambda x, y, c=clave: _dentro_icono_control(c, x, y), size=24)
        iconos[clave] = {
            "normal": _renderizar_icono_aa(mat, GRIS, NEGRO),
            "hover": _renderizar_icono_aa(mat, BLANCO, NEGRO),
            "activo": _renderizar_icono_aa(mat, VERDE, NEGRO),
            "activo_hover": _renderizar_icono_aa(mat, VERDE_HOVER, NEGRO),
        }
    return iconos


class BarraDeslizante(tk.Canvas):
    def __init__(self, parent, width=200, height=16, bg=NEGRO, on_change=None, on_release=None):
        super().__init__(
            parent, width=width, height=height, bg=bg,
            highlightthickness=0, cursor="hand2"
        )
        self.valor = 0.0
        self.on_change = on_change
        self.on_release = on_release
        self._arrastrando = False
        self._hover = False

        self.bind("<Configure>", lambda e: self._redibujar())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)

    def set_valor(self, frac):
        if self._arrastrando:
            return
        self.valor = max(0.0, min(1.0, float(frac or 0.0)))
        self._redibujar()

    def _frac_desde_x(self, x):
        w = max(1, self.winfo_width())
        margen = 6
        util = max(1, w - margen * 2)
        return max(0.0, min(1.0, (x - margen) / util))

    def _on_enter(self, _):
        self._hover = True
        self._redibujar()

    def _on_leave(self, _):
        self._hover = False
        self._redibujar()

    def _on_press(self, e):
        self._arrastrando = True
        self.valor = self._frac_desde_x(e.x)
        self._redibujar()
        if self.on_change:
            self.on_change(self.valor)

    def _on_drag(self, e):
        if not self._arrastrando:
            return
        self.valor = self._frac_desde_x(e.x)
        self._redibujar()
        if self.on_change:
            self.on_change(self.valor)

    def _on_release(self, e):
        if not self._arrastrando:
            return
        self._arrastrando = False
        self.valor = self._frac_desde_x(e.x)
        self._redibujar()
        if self.on_release:
            self.on_release(self.valor)

    def _redibujar(self):
        self.delete("all")
        w = max(20, self.winfo_width())
        h = max(10, self.winfo_height())
        yc = h // 2
        margen = 6
        x0 = margen
        x1 = w - margen
        x_val = x0 + (x1 - x0) * self.valor

        activo = self._hover or self._arrastrando
        color_fill = VERDE if activo else BLANCO

        self.create_line(x0, yc, x1, yc, fill="#4D4D4D", width=4, capstyle=tk.ROUND)
        if x_val > x0:
            self.create_line(x0, yc, x_val, yc, fill=color_fill, width=4, capstyle=tk.ROUND)

        if activo:
            r = 6
            self.create_oval(x_val - r, yc - r, x_val + r, yc + r, fill=BLANCO, outline="")


class Tooltip:
    """Etiqueta flotante estilo oscuro con soporte para texto dinámico."""

    def __init__(self, widget, texto, delay=350):
        self.widget = widget
        self.texto = texto
        self.delay = delay
        self.win = None
        self.lbl = None
        self._job = None

        widget.bind("<Enter>", self._programar, add="+")
        widget.bind("<Leave>", self._cancelar, add="+")
        widget.bind("<ButtonPress>", self._cancelar, add="+")

    def _obtener_texto(self):
        return self.texto() if callable(self.texto) else str(self.texto or "")

    def _programar(self, _=None):
        self._cancelar()
        self._job = self.widget.after(self.delay, self._mostrar)

    def _cancelar(self, _=None):
        if self._job:
            try:
                self.widget.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        self.ocultar()

    def _mostrar(self):
        self._job = None
        txt = self._obtener_texto()
        if not txt or not self.widget.winfo_exists():
            return

        self.ocultar()
        self.win = tk.Toplevel(self.widget)
        self.win.wm_overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass

        borde = tk.Frame(self.win, bg="#3E3E3E", padx=1, pady=1)
        borde.pack()

        self.lbl = tk.Label(
            borde, text=txt, bg="#282828", fg=BLANCO,
            font=(FUENTE_UI, 9, "bold"), padx=10, pady=5
        )
        self.lbl.pack()

        self.win.update_idletasks()
        tw = self.win.winfo_reqwidth()
        th = self.win.winfo_reqheight()

        wx = self.widget.winfo_rootx()
        wy = self.widget.winfo_rooty()
        ww = self.widget.winfo_width()
        wh = self.widget.winfo_height()
        sw = self.widget.winfo_screenwidth()

        x = max(6, min(sw - tw - 6, wx + (ww - tw) // 2))
        y = wy - th - 8
        if y < 6:
            y = wy + wh + 6

        self.win.wm_geometry(f"+{x}+{y}")

    def actualizar(self):
        if self.win and self.lbl and self.win.winfo_exists():
            txt = self._obtener_texto()
            if txt:
                self.lbl.config(text=txt)
            else:
                self.ocultar()

    def ocultar(self):
        if self.win:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.lbl = None


class TooltipCanvas:
    """Etiqueta flotante para íconos dibujados dentro de un Canvas (como filas de canciones)."""

    def __init__(self, canvas, delay=350):
        self.canvas = canvas
        self.delay = delay
        self.win = None
        self.lbl = None
        self._job = None
        self._clave_actual = None

    def programar(self, clave, x_root, y_root, texto):
        if clave == self._clave_actual and (self._job or self.win):
            return
        self.ocultar()
        self._clave_actual = clave
        self._job = self.canvas.after(self.delay, lambda: self._mostrar(x_root, y_root, texto))

    def _mostrar(self, x_root, y_root, texto):
        self._job = None
        if not texto or not self.canvas.winfo_exists():
            return

        self.win = tk.Toplevel(self.canvas)
        self.win.wm_overrideredirect(True)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass

        borde = tk.Frame(self.win, bg="#3E3E3E", padx=1, pady=1)
        borde.pack()

        self.lbl = tk.Label(
            borde, text=texto, bg="#282828", fg=BLANCO,
            font=(FUENTE_UI, 9, "bold"), padx=10, pady=5
        )
        self.lbl.pack()

        self.win.update_idletasks()
        tw = self.win.winfo_reqwidth()
        th = self.win.winfo_reqheight()
        sw = self.canvas.winfo_screenwidth()

        x = max(6, min(sw - tw - 6, x_root - tw // 2))
        y = max(6, y_root - th - 14)
        self.win.wm_geometry(f"+{x}+{y}")

    def ocultar(self):
        self._clave_actual = None
        if self._job:
            try:
                self.canvas.after_cancel(self._job)
            except Exception:
                pass
            self._job = None
        if self.win:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
            self.lbl = None