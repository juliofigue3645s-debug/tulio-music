"""
Tulio Music - Reproductor Híbrido Streaming-First
Ejecutar este archivo para iniciar el reproductor.
"""
import os
import re
import shutil
import sys
import time
import random
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
import tkinter.font as tkfont

from backend import LogicaReproductor, FEEDS_INICIO, obtener_directorio_seguro
import ui

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DATA_DIR = obtener_directorio_seguro("datos")
RUTA_BD = os.path.join(DATA_DIR, "musica.db")

_bd_legado = os.path.join(BASE_DIR, "musica.db")
if _bd_legado != RUTA_BD and os.path.isfile(_bd_legado) and not os.path.exists(RUTA_BD):
    try:
        shutil.copy2(_bd_legado, RUTA_BD)
    except OSError:
        pass

ALTO_FILA = 52
RE_LRC = re.compile(r"\[(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?\]")
RE_LRC_META = re.compile(r"^\[(ti|ar|al|au|length|by|offset|re|ve):([^\]]*)\]$", re.I)


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("Tulio Music")
        self.root.geometry("1150x710")
        self.root.minsize(980, 610)
        self.root.configure(bg=ui.NEGRO)

        self.logo_img = ui.cargar_logo(42)
        if self.logo_img:
            self.root.iconphoto(True, self.logo_img)
        ruta_ico = ui.ruta_recurso("icono.ico")
        if os.path.exists(ruta_ico):
            try:
                self.root.iconbitmap(ruta_ico)
            except Exception:
                pass

        self.nav_icons = ui.crear_iconos_nav(22)
        self.dl_icons = ui.crear_iconos_descarga(21)
        self.ctrl_icons = ui.crear_iconos_controles()
        self.dl_anim_step = 0
        self._hover_ctrl = None

        self.backend = LogicaReproductor(
            RUTA_BD,
            on_track_change=self._al_cambiar_pista,
            on_loading=self._al_estado_carga
        )

        self.vista = ("inicio",)
        self.vista_anterior = ("inicio",)
        self.feed_actual = "para_ti"
        self.cargando_feed = False
        self.modo_busqueda = "internet"
        self.filtro_biblioteca = "guardadas"
        self.buscando_web = False
        self.descargando_ids = set()

        self.lista = []
        self.playlists = []
        self.n_fav = 0
        self.sel_id = None
        self.hover_idx = None
        self.busqueda_var = tk.StringVar()
        self.toast_job = None
        self.search_job = None

        # Estado y motor visual de letras estilo Spotify
        self.letra_cid = None
        self.letra_sincronizada = False
        self.letra_lineas = []
        self.letra_layout = []
        self.letra_total_h = 0.0
        self.letra_linea_activa = -1
        self.letra_hover_idx = None
        self.letra_scroll_y = 0.0
        self.letra_manual_hasta = 0.0
        self.letra_offset_tiempo = 0.0
        self.letra_mensaje_info = ""
        self._btn_centrar_bbox = None

        self.font_letra_normal = tkfont.Font(family=ui.FUENTE_UI, size=16, weight="bold")
        self.font_letra_activa = tkfont.Font(family=ui.FUENTE_UI, size=20, weight="bold")
        self.font_letra_info = tkfont.Font(family=ui.FUENTE_UI, size=13, weight="normal")
        self.font_letra_badge = tkfont.Font(family=ui.FUENTE_UI, size=9, weight="bold")

        self._construir_interfaz()
        self._vincular_atajos()
        self.recargar()

        self.root.protocol("WM_DELETE_WINDOW", self.cerrar)
        self.root.after(250, self._bucle_actualizacion)
        self.root.after(33, self._bucle_animacion_letra)

    def _construir_interfaz(self):
        self.contenedor_sup = tk.Frame(self.root, bg=ui.NEGRO)
        self.contenedor_sup.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=8, pady=(8, 0))

        self._construir_lateral()
        self._construir_principal()
        self._construir_barra_inferior()

        self.lbl_toast = tk.Label(
            self.root, text="", bg=ui.BLANCO, fg=ui.NEGRO,
            font=(ui.FUENTE_UI, 10, "bold"), padx=18, pady=7
        )

    def _construir_lateral(self):
        self.side = tk.Frame(self.contenedor_sup, bg=ui.PANEL, width=250)
        self.side.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        self.side.pack_propagate(False)

        brand = tk.Frame(self.side, bg=ui.PANEL)
        brand.pack(fill=tk.X, padx=16, pady=(18, 16))

        if self.logo_img:
            lbl_logo = tk.Label(brand, image=self.logo_img, bg=ui.PANEL, bd=0, padx=0)
            lbl_logo.pack(side=tk.LEFT, padx=(0, 6))
        else:
            cv_logo = tk.Canvas(brand, width=40, height=40, bg=ui.PANEL, highlightthickness=0)
            cv_logo.create_polygon(8, 5, 8, 35, 34, 20, fill=ui.VERDE)
            cv_logo.pack(side=tk.LEFT, padx=(0, 6))

        tk.Label(
            brand, text="Tulio Music", bg=ui.PANEL, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 16, "bold"), padx=0
        ).pack(side=tk.LEFT)

        self.btns_nav = {}
        nav_items = [
            ("inicio", "Inicio"),
            ("buscar", "Buscar"),
            ("biblioteca", "Tu biblioteca")
        ]
        for clave, texto in nav_items:
            row = tk.Frame(self.side, bg=ui.PANEL, cursor="hand2")
            row.pack(fill=tk.X, padx=8, pady=2)

            lbl_ico = tk.Label(
                row, image=self.nav_icons[clave]["inactivo"],
                bg=ui.PANEL, bd=0
            )
            lbl_ico.pack(side=tk.LEFT, padx=(12, 14), pady=9)

            lbl_txt = tk.Label(
                row, text=texto, bg=ui.PANEL, fg=ui.GRIS,
                font=(ui.FUENTE_UI, 11, "bold"), anchor="w"
            )
            lbl_txt.pack(side=tk.LEFT, fill=tk.X, expand=True, pady=9)

            def _on_enter(e, r=row, li=lbl_ico, lt=lbl_txt, c=clave):
                r.config(bg=ui.HOVER)
                li.config(bg=ui.HOVER, image=self.nav_icons[c]["hover"])
                lt.config(bg=ui.HOVER, fg=ui.BLANCO)

            def _on_leave(e, r=row, li=lbl_ico, lt=lbl_txt, c=clave):
                activo = (self.vista[0] == c)
                r.config(bg=ui.PANEL)
                li.config(bg=ui.PANEL, image=self.nav_icons[c]["activo" if activo else "inactivo"])
                lt.config(bg=ui.PANEL, fg=ui.BLANCO if activo else ui.GRIS)

            for w in (row, lbl_ico, lbl_txt):
                w.bind("<Button-1>", lambda e, c=clave: self.ir((c,)))
                w.bind("<Enter>", _on_enter)
                w.bind("<Leave>", _on_leave)

            self.btns_nav[clave] = (lbl_ico, lbl_txt)

        tk.Frame(self.side, bg=ui.BORDE, height=1).pack(fill=tk.X, padx=16, pady=12)

        cont_pl = tk.Frame(self.side, bg=ui.PANEL)
        cont_pl.pack(fill=tk.BOTH, expand=True, padx=4)

        self.canvas_side = tk.Canvas(cont_pl, bg=ui.PANEL, highlightthickness=0)
        self.canvas_side.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.frame_playlists = tk.Frame(self.canvas_side, bg=ui.PANEL)
        self.win_side = self.canvas_side.create_window((0, 0), window=self.frame_playlists, anchor="nw")

        self.frame_playlists.bind(
            "<Configure>",
            lambda e: self.canvas_side.configure(scrollregion=self.canvas_side.bbox("all"))
        )
        self.canvas_side.bind(
            "<Configure>",
            lambda e: self.canvas_side.itemconfig(self.win_side, width=e.width)
        )

        btn_crear = tk.Label(
            self.side, text="+  Crear playlist", bg=ui.TARJETA, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 10, "bold"), pady=9, cursor="hand2"
        )
        btn_crear.pack(fill=tk.X, padx=14, pady=12)
        btn_crear.bind("<Button-1>", lambda e: self.crear_playlist())
        btn_crear.bind("<Enter>", lambda e: btn_crear.config(bg=ui.ACTIVO))
        btn_crear.bind("<Leave>", lambda e: btn_crear.config(bg=ui.TARJETA))

    def _construir_principal(self):
        self.main = tk.Frame(self.contenedor_sup, bg=ui.FONDO)
        self.main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.header = tk.Frame(self.main, bg=ui.ESMERALDA)
        self.header.pack(side=tk.TOP, fill=tk.X)

        self.tabla_head = tk.Frame(self.main, bg=ui.FONDO, height=34)
        self.tabla_head.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(8, 0))
        self.tabla_head.pack_propagate(False)

        tk.Label(
            self.tabla_head, text="#", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), width=4
        ).place(x=8, y=6)
        self.lbl_col_titulo = tk.Label(
            self.tabla_head, text="Título", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="w"
        )
        self.lbl_col_titulo.place(x=92, y=6)

        self.lbl_col_tag = tk.Label(
            self.tabla_head, text="Fuente", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="e"
        )
        self.lbl_col_dur = tk.Label(
            self.tabla_head, text="Duración", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="e"
        )
        self.lbl_col_dl = tk.Label(
            self.tabla_head, text="Offline", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="center"
        )
        self.lbl_col_fav = tk.Label(
            self.tabla_head, text="Fav", bg=ui.FONDO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="center"
        )

        self.sep_tabla = tk.Frame(self.main, bg=ui.BORDE, height=1)
        self.sep_tabla.pack(side=tk.TOP, fill=tk.X, padx=16)

        self.cont_lista = tk.Frame(self.main, bg=ui.FONDO)
        self.cont_lista.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=(8, 4), pady=4)

        self.canvas_lista = tk.Canvas(self.cont_lista, bg=ui.FONDO, highlightthickness=0)
        self.scroll_lista = tk.Scrollbar(self.cont_lista, orient=tk.VERTICAL, command=self.canvas_lista.yview)
        self.canvas_lista.configure(yscrollcommand=self._on_yscroll)

        self.scroll_lista.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas_lista.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas_lista.bind("<Configure>", lambda e: self._actualizar_scroll_y_dibujar())
        self.canvas_lista.bind("<Motion>", self._on_lista_motion)
        self.canvas_lista.bind("<Leave>", self._on_lista_leave)
        self.canvas_lista.bind("<Button-1>", self._on_lista_click)
        self.canvas_lista.bind("<Button-3>", self._on_lista_right_click)

        self.tip_lista = ui.TooltipCanvas(self.canvas_lista)

        # Panel Canvas animado estilo Spotify para la letra
        self.cont_letra = tk.Frame(self.main, bg=ui.FONDO)
        self.canvas_letra = tk.Canvas(self.cont_letra, bg=ui.FONDO, highlightthickness=0)
        self.canvas_letra.pack(fill=tk.BOTH, expand=True)

        self.canvas_letra.bind("<Configure>", lambda e: self._recalcular_layout_letra())
        self.canvas_letra.bind("<Motion>", self._on_letra_motion)
        self.canvas_letra.bind("<Leave>", self._on_letra_leave)
        self.canvas_letra.bind("<Button-1>", self._on_letra_click)

    def _on_yscroll(self, first, last):
        self.scroll_lista.set(first, last)
        self._dibujar_lista_visible()

    def _construir_barra_inferior(self):
        self.barra = tk.Frame(self.root, bg=ui.NEGRO, height=96)
        self.barra.pack(side=tk.BOTTOM, fill=tk.X)
        self.barra.pack_propagate(False)

        izq = tk.Frame(self.barra, bg=ui.NEGRO, width=320)
        izq.pack(side=tk.LEFT, fill=tk.Y, padx=14)
        izq.pack_propagate(False)

        self.lbl_now_cover = tk.Label(
            izq, text="♪", bg=ui.TARJETA, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 16, "bold"), width=4, height=2
        )
        self.lbl_now_cover.pack(side=tk.LEFT, anchor="center")

        self.btn_now_fav = tk.Label(
            izq, text="♡", bg=ui.NEGRO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 16), cursor="hand2"
        )
        self.btn_now_fav.pack(side=tk.RIGHT, anchor="center", padx=(4, 2))
        self.btn_now_fav.bind("<Button-1>", lambda e: self._toggle_fav_actual())

        self.btn_now_dl = tk.Label(
            izq, image=self.dl_icons[ui.NEGRO]["normal"], bg=ui.NEGRO,
            bd=0, cursor="hand2"
        )
        self.btn_now_dl.pack(side=tk.RIGHT, anchor="center", padx=(6, 4))
        self.btn_now_dl.bind("<Button-1>", lambda e: self._descargar_actual())
        self.btn_now_dl.bind("<Enter>", self._on_now_dl_enter)
        self.btn_now_dl.bind("<Leave>", self._on_now_dl_leave)

        info_box = tk.Frame(izq, bg=ui.NEGRO)
        info_box.pack(side=tk.LEFT, fill=tk.X, expand=True, anchor="center", padx=(12, 6))

        self.lbl_now_titulo = tk.Label(
            info_box, text="Elige una canción", bg=ui.NEGRO, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="w"
        )
        self.lbl_now_titulo.pack(fill=tk.X)

        self.lbl_now_artista = tk.Label(
            info_box, text="", bg=ui.NEGRO, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 9), anchor="w"
        )
        self.lbl_now_artista.pack(fill=tk.X)

        der = tk.Frame(self.barra, bg=ui.NEGRO, width=255)
        der.pack(side=tk.RIGHT, fill=tk.Y, padx=14)
        der.pack_propagate(False)

        vol_box = tk.Frame(der, bg=ui.NEGRO)
        vol_box.pack(expand=True, anchor="center")

        self.btn_letra = self._crear_btn_icono(
            vol_box, "lyrics", self.ctrl_icons["lyrics"]["normal"], self._alternar_vista_letra
        )
        self.btn_letra.pack(side=tk.LEFT, anchor="center", padx=(0, 14))

        self.btn_mute = self._crear_btn_icono(
            vol_box, "mute", self.ctrl_icons["vol_on"]["normal"], self._toggle_mute
        )
        self.btn_mute.pack(side=tk.LEFT, anchor="center", padx=(0, 8))

        self.slider_vol = ui.BarraDeslizante(
            vol_box, width=120, height=24, bg=ui.NEGRO,
            on_change=self._cambiar_volumen, on_release=self._cambiar_volumen
        )
        self.slider_vol.pack(side=tk.LEFT, anchor="center")
        self.slider_vol.set_valor(self.backend.volumen)

        centro = tk.Frame(self.barra, bg=ui.NEGRO)
        centro.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        botones = tk.Frame(centro, bg=ui.NEGRO)
        botones.pack(pady=(10, 4))

        self.btn_shuffle = self._crear_btn_icono(
            botones, "shuffle", self.ctrl_icons["shuffle"]["normal"], self._toggle_shuffle
        )
        self.btn_shuffle.pack(side=tk.LEFT, anchor="center", padx=15)

        self.btn_ant = self._crear_btn_icono(
            botones, "prev", self.ctrl_icons["prev"]["normal"], lambda: self.backend.anterior()
        )
        self.btn_ant.pack(side=tk.LEFT, anchor="center", padx=15)

        self.btn_play = self._crear_btn_icono(
            botones, "play", self.ctrl_icons["play"]["normal"], self.reproducir_desde_barra
        )
        self.btn_play.pack(side=tk.LEFT, anchor="center", padx=16)

        self.btn_sig = self._crear_btn_icono(
            botones, "next", self.ctrl_icons["next"]["normal"], lambda: self.backend.siguiente()
        )
        self.btn_sig.pack(side=tk.LEFT, anchor="center", padx=15)

        self.btn_repeat = self._crear_btn_icono(
            botones, "repeat", self.ctrl_icons["repeat"]["normal"], self._toggle_repeat
        )
        self.btn_repeat.pack(side=tk.LEFT, anchor="center", padx=15)

        prog_box = tk.Frame(centro, bg=ui.NEGRO)
        prog_box.pack(fill=tk.X, padx=30)

        self.lbl_t_actual = tk.Label(prog_box, text="0:00", bg=ui.NEGRO, fg=ui.GRIS, font=(ui.FUENTE_UI, 9), width=5, anchor="e")
        self.lbl_t_actual.pack(side=tk.LEFT, anchor="center", padx=(0, 8))

        self.slider_prog = ui.BarraDeslizante(
            prog_box, width=420, height=16, bg=ui.NEGRO,
            on_release=self._seek_progreso
        )
        self.slider_prog.pack(side=tk.LEFT, fill=tk.X, expand=True, anchor="center")

        self.lbl_t_total = tk.Label(prog_box, text="0:00", bg=ui.NEGRO, fg=ui.GRIS, font=(ui.FUENTE_UI, 9), width=5, anchor="w")
        self.lbl_t_total.pack(side=tk.LEFT, anchor="center", padx=(8, 0))

        self.tips_barra = [
            ui.Tooltip(self.btn_now_dl, self._texto_tip_descarga_actual),
            ui.Tooltip(self.btn_now_fav, self._texto_tip_fav_actual),
            ui.Tooltip(self.btn_shuffle, lambda: "Desactivar aleatorio" if self.backend.shuffle else "Activar aleatorio"),
            ui.Tooltip(self.btn_ant, "Anterior"),
            ui.Tooltip(self.btn_play, lambda: "Reproducir" if (self.backend.actual is None or self.backend.pausado) else "Pausar"),
            ui.Tooltip(self.btn_sig, "Siguiente"),
            ui.Tooltip(self.btn_repeat, self._texto_tip_repeat),
            ui.Tooltip(self.btn_letra, lambda: "Cerrar letra" if self.vista[0] == "letra" else "Ver letra"),
            ui.Tooltip(self.btn_mute, lambda: "Activar sonido" if (self.backend.silencio or self.backend.volumen == 0) else "Silenciar"),
        ]

    def _crear_btn_icono(self, parent, clave, img_inicial, cmd):
        lbl = tk.Label(parent, image=img_inicial, bg=ui.NEGRO, bd=0, cursor="hand2")
        lbl.bind("<Button-1>", lambda e: cmd())
        lbl.bind("<Enter>", lambda e, c=clave: self._on_ctrl_enter(c))
        lbl.bind("<Leave>", lambda e: self._on_ctrl_leave())
        return lbl

    def _on_ctrl_enter(self, clave):
        self._hover_ctrl = clave
        self._refrescar_estados_controles()

    def _on_ctrl_leave(self):
        self._hover_ctrl = None
        self._refrescar_estados_controles()

    def ir(self, vista):
        if vista[0] != "letra":
            self.vista_anterior = vista
        self.vista = vista
        self.sel_id = None
        self.hover_idx = None
        self.tip_lista.ocultar()
        self.canvas_lista.yview_moveto(0)
        self.recargar()

    def _alternar_vista_letra(self):
        if self.vista[0] == "letra":
            self.ir(self.vista_anterior)
        else:
            if not self.backend.actual:
                self.aviso("Reproduce una canción para ver su letra")
                return
            self.vista_anterior = self.vista
            self.ir(("letra",))

    def _al_cambiar_pista(self):
        self.root.after(0, self._aplicar_cambio_pista_ui)

    def _aplicar_cambio_pista_ui(self):
        if self.backend.actual:
            self.backend.actual = self.backend.db.cancion(self.backend.actual["id"])
        if self.vista[0] == "letra":
            self._cargar_letra_actual()
        else:
            self._dibujar_lista_visible()
        self._actualizar_barra_inferior()

    def _al_estado_carga(self, mensaje):
        self.root.after(0, lambda: self._aplicar_estado_carga_ui(mensaje))

    def _aplicar_estado_carga_ui(self, mensaje):
        if mensaje:
            self.lbl_now_titulo.config(text=self._recortar(mensaje, 25))
            self.lbl_now_artista.config(text="Cargando audio...")
            self.aviso(mensaje)
        else:
            self._actualizar_barra_inferior()

    def _mostrar_modo_panel(self, modo_letra):
        if modo_letra:
            self.tabla_head.pack_forget()
            self.sep_tabla.pack_forget()
            self.cont_lista.pack_forget()
            if not self.cont_letra.winfo_ismapped():
                self.cont_letra.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=4, pady=4)
        else:
            self.cont_letra.pack_forget()
            if not self.tabla_head.winfo_ismapped():
                self.tabla_head.pack(side=tk.TOP, fill=tk.X, padx=8, pady=(8, 0))
                self.sep_tabla.pack(side=tk.TOP, fill=tk.X, padx=16)
                self.cont_lista.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=(8, 4), pady=4)

    def _sincronizar_estados_items(self):
        db = self.backend.db
        for item in self.lista:
            if item.get("id"):
                reg = db.cancion(item["id"])
                if reg:
                    item["favorita"] = reg["favorita"]
                    item["origen"] = reg["origen"]
                    item["ruta"] = reg["ruta"]
                    item["veces_reproducida"] = reg["veces_reproducida"]

    def recargar(self):
        v = self.vista
        db = self.backend.db

        if v[0] == "buscar":
            if self.modo_busqueda == "local":
                self.lista = db.listar("buscar", texto=self.busqueda_var.get())
            else:
                self._sincronizar_estados_items()
        elif v[0] == "favoritas":
            self.lista = db.listar("favoritas")
        elif v[0] == "playlist":
            self.lista = db.listar("playlist", v[1])
        elif v[0] == "biblioteca":
            self.lista = db.listar(self.filtro_biblioteca)
        elif v[0] == "letra":
            pass
        else:
            if self.feed_actual == "top_local":
                self.lista = db.listar("top")
            else:
                self._cargar_feed_inicio(self.feed_actual)

        etiqueta_col = "Título"
        if v[0] == "inicio":
            nombre_feed = next((nom for cl, nom in FEEDS_INICIO if cl == self.feed_actual), "Para ti")
            etiqueta_col = f"Mix · {nombre_feed}"
        self.lbl_col_titulo.config(text=etiqueta_col)

        self.playlists = db.playlists()
        self.n_fav = db.contar_favoritas()

        if v[0] == "playlist" and not any(p["id"] == v[1] for p in self.playlists):
            self.vista = ("inicio",)
            return self.recargar()

        if self.backend.actual:
            self.backend.actual = db.cancion(self.backend.actual["id"])

        for clave, (lbl_ico, lbl_txt) in self.btns_nav.items():
            activo = (v[0] == clave)
            lbl_ico.config(image=self.nav_icons[clave]["activo" if activo else "inactivo"])
            lbl_txt.config(fg=ui.BLANCO if activo else ui.GRIS)

        self._renderizar_playlists_laterales()
        self._renderizar_cabecera()

        if v[0] == "letra":
            self._mostrar_modo_panel(True)
            self._cargar_letra_actual()
        else:
            self._mostrar_modo_panel(False)
            self._actualizar_scroll_y_dibujar()

        self._actualizar_barra_inferior()

    # ------------------------------------------------------------
    #  FEED DE INICIO STREAMING
    # ------------------------------------------------------------
    def _seleccionar_feed_inicio(self, categoria):
        if self.feed_actual == categoria and self.lista:
            return
        self.feed_actual = categoria
        self.hover_idx = None
        self.canvas_lista.yview_moveto(0)
        self.recargar()

    def _cargar_feed_inicio(self, categoria, forzar=False):
        if not forzar and categoria in self.backend._feed_cache:
            self.cargando_feed = False
            self.lista = list(self.backend._feed_cache[categoria])
            self._sincronizar_estados_items()
            return

        self.cargando_feed = True
        self.lista = []

        def _callback(resultados, error):
            self.root.after(0, lambda: self._on_feed_inicio_recibido(categoria, resultados, error))

        self.backend.obtener_feed_inicio(categoria, _callback, forzar=forzar)

    def _on_feed_inicio_recibido(self, categoria, resultados, error):
        if self.vista[0] != "inicio" or self.feed_actual != categoria:
            return
        self.cargando_feed = False
        if error:
            self.aviso(error)
        self.lista = resultados
        self._sincronizar_estados_items()
        self._actualizar_scroll_y_dibujar()

    # ------------------------------------------------------------
    #  BÚSQUEDA DUAL (EN INTERNET POR DEFECTO / BIBLIOTECA Y LOCAL)
    # ------------------------------------------------------------
    def _cambiar_modo_busqueda(self, modo):
        if self.modo_busqueda == modo:
            return
        self.modo_busqueda = modo
        self.hover_idx = None
        self.canvas_lista.yview_moveto(0)
        if modo == "local":
            self.lista = self.backend.db.listar("buscar", texto=self.busqueda_var.get())
        else:
            self.lista = []
            if self.busqueda_var.get().strip():
                self._ejecutar_busqueda_online()
        self.recargar()

    def _ejecutar_busqueda_online(self):
        q = self.busqueda_var.get().strip()
        if not q:
            self.aviso("Escribe el nombre de una canción o artista")
            return

        self.buscando_web = True
        self.lista = []
        self._actualizar_scroll_y_dibujar()

        def _callback(resultados, error):
            self.root.after(0, lambda: self._on_resultados_online(resultados, error))

        self.backend.buscar_online(q, _callback)

    def _on_resultados_online(self, resultados, error):
        self.buscando_web = False
        if self.vista[0] != "buscar" or self.modo_busqueda != "internet":
            return
        if error:
            self.aviso(error)
        self.lista = resultados
        self.canvas_lista.yview_moveto(0)
        self._actualizar_scroll_y_dibujar()

    # ------------------------------------------------------------
    #  DESCARGA OFFLINE CON UN CLIC
    # ------------------------------------------------------------
    def _descargar_cancion_online(self, item):
        fid = item.get("fuente_id") or item.get("id")
        if not fid or fid in self.descargando_ids:
            return
        if item.get("origen") in ("local", "descargada"):
            self.aviso("Esta canción ya está disponible sin conexión")
            return

        self.descargando_ids.add(fid)
        self._dibujar_lista_visible()
        self._actualizar_barra_inferior()
        self.aviso(f"Descargando '{item['titulo']}'...")

        def _callback(ok, msg, nuevo_cid):
            self.root.after(0, lambda: self._on_descarga_terminada(fid, ok, msg, item, nuevo_cid))

        self.backend.descargar_permanente(item, _callback)

    def _descargar_actual(self):
        c = self.backend.actual
        if not c:
            return
        if c.get("origen") in ("local", "descargada"):
            self.aviso("Esta canción ya está guardada en tu PC")
            return
        self._descargar_cancion_online(c)

    def _on_descarga_terminada(self, fid, ok, msg, item, nuevo_cid):
        self.descargando_ids.discard(fid)
        if ok and nuevo_cid:
            item["id"] = nuevo_cid
            item["origen"] = "descargada"
            if self.backend.actual and self.backend.actual["id"] == nuevo_cid:
                self.backend.actual = self.backend.db.cancion(nuevo_cid)
            self._sincronizar_estados_items()
        self._dibujar_lista_visible()
        self._actualizar_barra_inferior()
        self.aviso(msg)

    def _on_now_dl_enter(self, _):
        c = self.backend.actual
        if not c:
            return
        fid_clave = c.get("fuente_id") or c.get("id")
        if fid_clave not in self.descargando_ids and c.get("origen") not in ("descargada", "local"):
            self.btn_now_dl.config(image=self.dl_icons[ui.NEGRO]["hover"])

    def _on_now_dl_leave(self, _):
        self._actualizar_barra_inferior()

    # ------------------------------------------------------------
    #  VISTA Y SINCRONIZACIÓN ESTILO SPOTIFY (CANVAS FLUIDO)
    # ------------------------------------------------------------
    def _parsear_letra(self, texto_crudo):
        lineas_raw = (texto_crudo or "").splitlines()
        timed = []
        plain = []
        offset_lrc = 0.0

        for linea in lineas_raw:
            s_linea = linea.strip()
            meta_m = RE_LRC_META.match(s_linea)
            if meta_m:
                if meta_m.group(1).lower() == "offset":
                    try:
                        offset_lrc = float(meta_m.group(2).strip()) / 1000.0
                    except ValueError:
                        pass
                continue

            matches = list(RE_LRC.finditer(linea))
            contenido = RE_LRC.sub("", linea).strip()
            if matches:
                for m in matches:
                    mins = int(m.group(1))
                    segs = int(m.group(2))
                    ms_str = m.group(3) or "0"
                    frac = int(ms_str) / (100.0 if len(ms_str) <= 2 else 1000.0)
                    t_total = max(0.0, mins * 60.0 + segs + frac - offset_lrc)
                    timed.append((t_total, contenido if contenido else "♪"))
            else:
                plain.append((None, s_linea))

        if len(timed) >= 2:
            timed.sort(key=lambda x: x[0])
            return True, timed
        return False, plain

    def _cargar_letra_actual(self, forzar_web=False):
        c = self.backend.actual
        if not c:
            self.letra_cid = None
            self.letra_lineas = []
            self.letra_layout = []
            self.letra_sincronizada = False
            self.letra_mensaje_info = "Reproduce una canción para ver su letra."
            self._dibujar_canvas_letra()
            return

        cid = c["id"]
        self.letra_cid = cid
        self.letra_linea_activa = -1
        self.letra_hover_idx = None
        self.letra_scroll_y = 0.0
        self.letra_manual_hasta = 0.0
        self.letra_offset_tiempo = 0.0

        if not forzar_web:
            local = self.backend.obtener_letra_local(cid)
            if local:
                self._aplicar_letra(local)
                return

        self.letra_lineas = []
        self.letra_layout = []
        self.letra_sincronizada = False
        self.letra_mensaje_info = f"Buscando letra para '{c['titulo']}'..."
        self._renderizar_cabecera()
        self._dibujar_canvas_letra()

        def _callback(resp_cid, letra_web):
            self.root.after(0, lambda: self._on_letra_web_recibida(resp_cid, letra_web))

        self.backend.buscar_letra_online(c, _callback)

    def _on_letra_web_recibida(self, resp_cid, letra_web):
        if letra_web:
            self.backend.db.guardar_letra(resp_cid, letra_web)
            if self.backend.actual and self.backend.actual["id"] == resp_cid:
                self.backend.actual["letra"] = letra_web

        if self.vista[0] != "letra" or self.letra_cid != resp_cid:
            return

        if letra_web:
            self._aplicar_letra(letra_web)
        else:
            self.letra_mensaje_info = (
                "No se encontró la letra automáticamente.\n\n"
                "Revisa con 'Editar info' que el título y artista sean correctos,\n"
                "o usa '+ Pegar / Editar' / '+ .lrc' para añadirla."
            )
            self._renderizar_cabecera()
            self._dibujar_canvas_letra()

    def _aplicar_letra(self, texto):
        self.letra_mensaje_info = ""
        self.letra_sincronizada, self.letra_lineas = self._parsear_letra(texto)
        self.letra_linea_activa = -1
        self.letra_scroll_y = 0.0
        self.letra_manual_hasta = 0.0
        self._renderizar_cabecera()
        self._recalcular_layout_letra(centrar_inmediato=True)

    def _envolver_texto(self, texto, fuente, max_w):
        if not texto:
            return [""]
        palabras = texto.split(" ")
        lineas = []
        actual = ""
        for p in palabras:
            prueba = f"{actual} {p}".strip()
            if fuente.measure(prueba) <= max_w or not actual:
                actual = prueba
            else:
                lineas.append(actual)
                actual = p
        if actual:
            lineas.append(actual)
        return lineas or [""]

    def _recalcular_layout_letra(self, centrar_inmediato=False):
        if self.vista[0] != "letra":
            return

        w = max(360, self.canvas_letra.winfo_width())
        h = max(240, self.canvas_letra.winfo_height())

        if self.letra_mensaje_info or not self.letra_lineas:
            self.letra_layout = []
            self.letra_total_h = float(h)
            self._dibujar_canvas_letra()
            return

        max_w = max(260, min(720, w - 180))
        y_cursor = h * 0.36 if self.letra_sincronizada else 36.0
        nuevo_layout = []

        for seg, texto in self.letra_lineas:
            sublineas = self._envolver_texto(texto, self.font_letra_activa, max_w)
            n_sub = len(sublineas)
            alto_linea = 34 if self.letra_sincronizada else 30
            alto_bloque = n_sub * alto_linea + 22
            y0 = y_cursor
            y1 = y0 + alto_bloque
            yc = (y0 + y1) / 2.0
            nuevo_layout.append({
                "seg": seg,
                "texto": texto,
                "sublineas": sublineas,
                "y0": y0,
                "y1": y1,
                "yc": yc,
                "alto": alto_bloque
            })
            y_cursor = y1 + (10 if self.letra_sincronizada else 4)

        self.letra_layout = nuevo_layout
        self.letra_total_h = y_cursor + (h * 0.45 if self.letra_sincronizada else 48.0)

        if self.letra_sincronizada:
            self._actualizar_estado_letra_activa(centrar_inmediato=centrar_inmediato)
        else:
            self.letra_scroll_y = max(0.0, min(self.letra_scroll_y, max(0.0, self.letra_total_h - h)))
            self._dibujar_canvas_letra()

    def _actualizar_estado_letra_activa(self, centrar_inmediato=False):
        if not self.letra_sincronizada or not self.letra_layout or not self.backend.actual:
            return False

        pos = self.backend.transcurrido() + self.letra_offset_tiempo + 0.15
        activa = -1
        for i, item in enumerate(self.letra_layout):
            seg = item["seg"]
            if seg is not None and seg <= pos:
                activa = i
            else:
                break

        cambio_linea = (activa != self.letra_linea_activa)
        self.letra_linea_activa = activa

        if centrar_inmediato and activa >= 0:
            h = max(240, self.canvas_letra.winfo_height())
            max_scroll = max(0.0, self.letra_total_h - h)
            self.letra_scroll_y = max(0.0, min(max_scroll, self.letra_layout[activa]["yc"] - h * 0.42))
            self._dibujar_canvas_letra()

        return cambio_linea

    def _bucle_animacion_letra(self):
        if self.vista[0] == "letra" and self.letra_sincronizada and self.letra_layout and self.backend.actual:
            cambio = self._actualizar_estado_letra_activa(centrar_inmediato=False)
            h = max(240, self.canvas_letra.winfo_height())
            max_scroll = max(0.0, self.letra_total_h - h)
            ahora = time.monotonic()

            necesita_dibujar = cambio
            if self.letra_linea_activa >= 0 and ahora >= self.letra_manual_hasta:
                objetivo = max(0.0, min(max_scroll, self.letra_layout[self.letra_linea_activa]["yc"] - h * 0.42))
                diff = objetivo - self.letra_scroll_y
                if abs(diff) > 0.6:
                    self.letra_scroll_y += diff * 0.20
                    necesita_dibujar = True
                elif diff != 0:
                    self.letra_scroll_y = objetivo
                    necesita_dibujar = True

            if necesita_dibujar:
                self._dibujar_canvas_letra()

        self.root.after(33, self._bucle_animacion_letra)

    def _dibujar_canvas_letra(self):
        cv = self.canvas_letra
        cv.delete("all")
        self._btn_centrar_bbox = None

        w = max(360, cv.winfo_width())
        h = max(240, cv.winfo_height())
        xc = w / 2.0

        if self.letra_mensaje_info:
            cv.create_text(
                xc, h * 0.36, text=self.letra_mensaje_info,
                fill=ui.GRIS, font=self.font_letra_info,
                justify=tk.CENTER, width=max(260, w - 120)
            )
            return

        if not self.letra_layout:
            cv.create_text(xc, h * 0.36, text="Sin letra disponible.", fill=ui.GRIS, font=self.font_letra_info)
            return

        card_w = max(300, min(780, w - 110))
        x_card0 = xc - card_w / 2.0
        x_card1 = xc + card_w / 2.0

        for i, item in enumerate(self.letra_layout):
            sy0 = item["y0"] - self.letra_scroll_y
            sy1 = item["y1"] - self.letra_scroll_y
            syc = item["yc"] - self.letra_scroll_y

            if sy1 < -40 or sy0 > h + 40:
                continue

            texto_bloque = "\n".join(item["sublineas"])

            if not self.letra_sincronizada:
                cv.create_text(
                    xc, syc, text=texto_bloque,
                    fill="#EAEAEA", font=self.font_letra_normal,
                    justify=tk.CENTER
                )
                continue

            es_activa = (i == self.letra_linea_activa)
            es_pasada = (self.letra_linea_activa >= 0 and i < self.letra_linea_activa)
            es_hover = (i == self.letra_hover_idx)

            if es_activa:
                cv.create_rectangle(
                    x_card0, sy0 + 2, x_card1, sy1 - 2,
                    fill="#1E2C24", outline="#2E4A3A", width=1
                )
                cv.create_rectangle(
                    x_card0, sy0 + 2, x_card0 + 5, sy1 - 2,
                    fill=ui.VERDE, outline=""
                )
                cv.create_text(
                    xc, syc + 1, text=texto_bloque,
                    fill="#123822", font=self.font_letra_activa,
                    justify=tk.CENTER
                )
                cv.create_text(
                    xc, syc, text=texto_bloque,
                    fill=ui.BLANCO, font=self.font_letra_activa,
                    justify=tk.CENTER
                )
            elif es_pasada:
                color_txt = "#D8EFE2" if es_hover else "#9AB5A6"
                cv.create_text(
                    xc, syc, text=texto_bloque,
                    fill=color_txt, font=self.font_letra_normal,
                    justify=tk.CENTER
                )
            else:
                color_txt = "#E0E0E0" if es_hover else "#5E5E5E"
                cv.create_text(
                    xc, syc, text=texto_bloque,
                    fill=color_txt, font=self.font_letra_normal,
                    justify=tk.CENTER
                )

            if es_hover and not es_activa and item["seg"] is not None:
                cv.create_text(
                    x_card1 - 12, syc,
                    text=ui.fmt(item["seg"]),
                    fill=ui.VERDE, font=self.font_letra_badge,
                    anchor="e"
                )

        if self.letra_sincronizada and time.monotonic() < self.letra_manual_hasta:
            bx1 = w - 24
            by1 = h - 18
            bx0 = bx1 - 148
            by0 = by1 - 32
            self._btn_centrar_bbox = (bx0, by0, bx1, by1)
            cv.create_rectangle(bx0, by0, bx1, by1, fill=ui.VERDE, outline="")
            cv.create_text(
                (bx0 + bx1) / 2.0, (by0 + by1) / 2.0,
                text="↻ Centrar letra", fill=ui.NEGRO,
                font=self.font_letra_badge
            )

    def _indice_letra_en_y(self, y_widget):
        if not self.letra_sincronizada or not self.letra_layout:
            return None
        y_virtual = y_widget + self.letra_scroll_y
        for i, item in enumerate(self.letra_layout):
            if item["y0"] <= y_virtual <= item["y1"]:
                return i
        return None

    def _on_letra_motion(self, e):
        if self._btn_centrar_bbox:
            bx0, by0, bx1, by1 = self._btn_centrar_bbox
            if bx0 <= e.x <= bx1 and by0 <= e.y <= by1:
                self.canvas_letra.config(cursor="hand2")
                return

        idx = self._indice_letra_en_y(e.y)
        self.canvas_letra.config(cursor="hand2" if idx is not None else "")
        if idx != self.letra_hover_idx:
            self.letra_hover_idx = idx
            self._dibujar_canvas_letra()

    def _on_letra_leave(self, _):
        self.canvas_letra.config(cursor="")
        if self.letra_hover_idx is not None:
            self.letra_hover_idx = None
            self._dibujar_canvas_letra()

    def _on_letra_click(self, e):
        if self._btn_centrar_bbox:
            bx0, by0, bx1, by1 = self._btn_centrar_bbox
            if bx0 <= e.x <= bx1 and by0 <= e.y <= by1:
                self.letra_manual_hasta = 0.0
                self._actualizar_estado_letra_activa(centrar_inmediato=True)
                return

        idx = self._indice_letra_en_y(e.y)
        if idx is not None:
            seg = self.letra_layout[idx]["seg"]
            if seg is not None:
                self.letra_manual_hasta = 0.0
                self.backend.buscar_pos(max(0.0, seg - self.letra_offset_tiempo))
                self._actualizar_estado_letra_activa(centrar_inmediato=True)

    def _ajustar_offset_letra(self, delta):
        self.letra_offset_tiempo = round(self.letra_offset_tiempo + delta, 2)
        self.letra_manual_hasta = 0.0
        self._actualizar_estado_letra_activa(centrar_inmediato=True)
        signo = "+" if self.letra_offset_tiempo > 0 else ""
        self.aviso(f"Sincronización: {signo}{self.letra_offset_tiempo:.1f} s")

    def _cargar_archivo_lrc(self):
        c = self.backend.actual
        if not c:
            return
        ruta = filedialog.askopenfilename(
            parent=self.root, title="Selecciona archivo de letra",
            filetypes=[("Letras", "*.lrc *.txt")]
        )
        if not ruta:
            return
        contenido = self.backend._leer_archivo_texto(ruta)
        if contenido:
            self.backend.db.guardar_letra(c["id"], contenido)
            c["letra"] = contenido
            self._aplicar_letra(contenido)
            self.aviso("Letra cargada y guardada")

    def _editar_letra_modal(self):
        c = self.backend.actual
        if not c:
            return

        win = tk.Toplevel(self.root)
        win.title(f"Letra - {c['titulo']}")
        win.geometry("540x480")
        win.configure(bg=ui.PANEL)
        win.transient(self.root)
        win.grab_set()

        tk.Label(
            win, text=f"{c['titulo']} — {c['artista']}", bg=ui.PANEL, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 11, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=16, pady=(14, 4))

        tk.Label(
            win, text="Pega la letra normal o en formato sincronizado [mm:ss.xx]:",
            bg=ui.PANEL, fg=ui.GRIS, font=(ui.FUENTE_UI, 9), anchor="w"
        ).pack(fill=tk.X, padx=16, pady=(0, 8))

        editor = tk.Text(
            win, bg=ui.TARJETA, fg=ui.BLANCO, insertbackground=ui.BLANCO,
            font=(ui.FUENTE_UI, 11), relief=tk.FLAT, wrap=tk.WORD, padx=12, pady=10
        )
        editor.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 12))
        editor.insert("1.0", self.backend.obtener_letra_local(c["id"]))
        editor.focus_set()

        btns = tk.Frame(win, bg=ui.PANEL)
        btns.pack(fill=tk.X, padx=16, pady=(0, 14))

        def _guardar():
            nueva = editor.get("1.0", tk.END).strip()
            self.backend.db.guardar_letra(c["id"], nueva)
            c["letra"] = nueva
            win.destroy()
            if nueva:
                self._aplicar_letra(nueva)
                self.aviso("Letra guardada")
            else:
                self.letra_lineas = []
                self.letra_layout = []
                self.letra_sincronizada = False
                self.letra_mensaje_info = "Sin letra guardada."
                self._renderizar_cabecera()
                self._dibujar_canvas_letra()

        btn_ok = tk.Label(
            btns, text="Guardar letra", bg=ui.VERDE, fg=ui.NEGRO,
            font=(ui.FUENTE_UI, 10, "bold"), padx=16, pady=6, cursor="hand2"
        )
        btn_ok.pack(side=tk.RIGHT)
        btn_ok.bind("<Button-1>", lambda e: _guardar())

        btn_cancel = tk.Label(
            btns, text="Cancelar", bg=ui.TARJETA, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 10), padx=14, pady=6, cursor="hand2"
        )
        btn_cancel.pack(side=tk.RIGHT, padx=(0, 8))
        btn_cancel.bind("<Button-1>", lambda e: win.destroy())

    def _editar_info_modal(self, cid):
        c = self.backend.db.cancion(cid)
        if not c:
            return

        win = tk.Toplevel(self.root)
        win.title("Editar canción")
        win.geometry("460x250")
        win.resizable(False, False)
        win.configure(bg=ui.PANEL)
        win.transient(self.root)
        win.grab_set()

        tk.Label(
            win, text="Editar título y artista", bg=ui.PANEL, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 12, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=18, pady=(16, 12))

        tk.Label(
            win, text="Título", bg=ui.PANEL, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 9, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=18)

        ent_tit = tk.Entry(
            win, bg=ui.TARJETA, fg=ui.BLANCO, insertbackground=ui.BLANCO,
            relief=tk.FLAT, font=(ui.FUENTE_UI, 11)
        )
        ent_tit.pack(fill=tk.X, padx=18, pady=(4, 10), ipady=6)
        ent_tit.insert(0, c["titulo"])

        tk.Label(
            win, text="Artista", bg=ui.PANEL, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 9, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=18)

        ent_art = tk.Entry(
            win, bg=ui.TARJETA, fg=ui.BLANCO, insertbackground=ui.BLANCO,
            relief=tk.FLAT, font=(ui.FUENTE_UI, 11)
        )
        ent_art.pack(fill=tk.X, padx=18, pady=(4, 16), ipady=6)
        ent_art.insert(0, c["artista"])

        ent_tit.focus_set()
        ent_tit.select_range(0, tk.END)

        def _intercambiar():
            t_val = ent_tit.get()
            a_val = ent_art.get()
            ent_tit.delete(0, tk.END)
            ent_tit.insert(0, a_val)
            ent_art.delete(0, tk.END)
            ent_art.insert(0, t_val)

        def _guardar(event=None):
            nuevo_tit = ent_tit.get().strip()
            nuevo_art = ent_art.get().strip() or "Artista desconocido"
            if not nuevo_tit:
                self.aviso("El título no puede estar vacío")
                return

            self.backend.db.actualizar_cancion(cid, nuevo_tit, nuevo_art)

            for item in self.lista:
                if item["id"] == cid:
                    item["titulo"] = nuevo_tit
                    item["artista"] = nuevo_art
                    break

            if self.backend.actual and self.backend.actual["id"] == cid:
                self.backend.actual["titulo"] = nuevo_tit
                self.backend.actual["artista"] = nuevo_art
                self._actualizar_barra_inferior()

            win.destroy()
            if self.vista[0] == "letra":
                self._renderizar_cabecera()
            else:
                self._dibujar_lista_visible()
            self.aviso("Datos actualizados")

        ent_tit.bind("<Return>", _guardar)
        ent_art.bind("<Return>", _guardar)
        win.bind("<Escape>", lambda e: win.destroy())

        btns = tk.Frame(win, bg=ui.PANEL)
        btns.pack(fill=tk.X, padx=18, pady=(0, 14))

        btn_swap = tk.Label(
            btns, text="⇅ Intercambiar", bg=ui.TARJETA, fg=ui.GRIS,
            font=(ui.FUENTE_UI, 9, "bold"), padx=10, pady=6, cursor="hand2"
        )
        btn_swap.pack(side=tk.LEFT)
        btn_swap.bind("<Button-1>", lambda e: _intercambiar())
        btn_swap.bind("<Enter>", lambda e: btn_swap.config(fg=ui.BLANCO))
        btn_swap.bind("<Leave>", lambda e: btn_swap.config(fg=ui.GRIS))

        btn_ok = tk.Label(
            btns, text="Guardar", bg=ui.VERDE, fg=ui.NEGRO,
            font=(ui.FUENTE_UI, 10, "bold"), padx=16, pady=6, cursor="hand2"
        )
        btn_ok.pack(side=tk.RIGHT)
        btn_ok.bind("<Button-1>", _guardar)

        btn_cancel = tk.Label(
            btns, text="Cancelar", bg=ui.TARJETA, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 10), padx=14, pady=6, cursor="hand2"
        )
        btn_cancel.pack(side=tk.RIGHT, padx=(0, 8))
        btn_cancel.bind("<Button-1>", lambda e: win.destroy())

    # ------------------------------------------------------------
    #  PANEL LATERAL Y CABECERAS
    # ------------------------------------------------------------
    def _renderizar_playlists_laterales(self):
        for w in self.frame_playlists.winfo_children():
            w.destroy()

        self._crear_item_lateral(
            titulo="Canciones que te gustan",
            subtitulo=f"Lista · {self.n_fav} canciones",
            color_badge=ui.MORADO,
            icono_badge="♥",
            activo=(self.vista[0] == "favoritas"),
            on_click=lambda: self.ir(("favoritas",))
        )

        for pl in self.playlists:
            pid = pl["id"]
            self._crear_item_lateral(
                titulo=pl["nombre"],
                subtitulo=f"Playlist · {pl['total']} canciones",
                color_badge=ui.color_de(pl["nombre"]),
                icono_badge=pl["nombre"][:1].upper(),
                activo=(self.vista == ("playlist", pid)),
                on_click=lambda p=pid: self.ir(("playlist", p)),
                on_right_click=lambda e, p=pid: self._menu_playlist(e, p)
            )

    def _crear_item_lateral(self, titulo, subtitulo, color_badge, icono_badge, activo, on_click, on_right_click=None):
        bg_base = ui.ACTIVO if activo else ui.PANEL
        row = tk.Frame(self.frame_playlists, bg=bg_base, cursor="hand2")
        row.pack(fill=tk.X, padx=4, pady=2)

        badge = tk.Label(
            row, text=icono_badge, bg=color_badge, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 12, "bold"), width=3, height=1, pady=6
        )
        badge.pack(side=tk.LEFT, padx=(6, 10), pady=6)

        txt_box = tk.Frame(row, bg=bg_base)
        txt_box.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))

        lbl_t = tk.Label(
            txt_box, text=titulo, bg=bg_base,
            fg=ui.VERDE if activo else ui.BLANCO,
            font=(ui.FUENTE_UI, 10, "bold"), anchor="w"
        )
        lbl_t.pack(fill=tk.X)

        lbl_s = tk.Label(txt_box, text=subtitulo, bg=bg_base, fg=ui.GRIS, font=(ui.FUENTE_UI, 8), anchor="w")
        lbl_s.pack(fill=tk.X)

        widgets = (row, badge, txt_box, lbl_t, lbl_s)
        for w in widgets:
            w.bind("<Button-1>", lambda e: on_click())
            if on_right_click:
                w.bind("<Button-3>", on_right_click)
            w.bind("<Enter>", lambda e: [x.config(bg=ui.HOVER) for x in (row, txt_box, lbl_t, lbl_s)])
            w.bind("<Leave>", lambda e: [x.config(bg=bg_base) for x in (row, txt_box, lbl_t, lbl_s)])

    def _nombre_playlist_actual(self):
        for p in self.playlists:
            if p["id"] == self.vista[1]:
                return p["nombre"]
        return ""

    def _ir_biblioteca_filtro(self, filtro):
        self.filtro_biblioteca = filtro
        self.ir(("biblioteca",))

    def _renderizar_cabecera(self):
        for w in self.header.winfo_children():
            w.destroy()

        v = self.vista[0]
        if v == "letra":
            c = self.backend.actual
            bg_head = ui.color_de(c["titulo"]) if c else ui.ESMERALDA
            self.header.config(bg=bg_head)

            top_box = tk.Frame(self.header, bg=bg_head)
            top_box.pack(fill=tk.X, padx=22, pady=16)

            cover = tk.Label(
                top_box, text="🎤", bg="#141414", fg=ui.BLANCO,
                font=(ui.FUENTE_UI, 24, "bold"), width=4, height=2
            )
            cover.pack(side=tk.LEFT, padx=(0, 18))

            meta = tk.Frame(top_box, bg=bg_head)
            meta.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

            etiqueta = "LETRA SINCRONIZADA · KARAOKE" if self.letra_sincronizada else "LETRA"
            tk.Label(meta, text=etiqueta, bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 9, "bold"), anchor="w").pack(fill=tk.X)
            tk.Label(
                meta, text=c["titulo"] if c else "Sin reproducción",
                bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 21, "bold"), anchor="w"
            ).pack(fill=tk.X)

            acciones = tk.Frame(meta, bg=bg_head)
            acciones.pack(fill=tk.X, pady=(6, 0))

            tk.Label(
                acciones, text=c["artista"] if c else "Tulio Music",
                bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 10)
            ).pack(side=tk.LEFT, padx=(0, 14))

            self._crear_pildora(acciones, "Buscar online", lambda: self._cargar_letra_actual(forzar_web=True))
            if c:
                self._crear_pildora(acciones, "Editar info", lambda cid=c["id"]: self._editar_info_modal(cid))
            self._crear_pildora(acciones, "+ Pegar / Editar", self._editar_letra_modal)
            self._crear_pildora(acciones, "+ .lrc", self._cargar_archivo_lrc)
            if self.letra_sincronizada:
                self._crear_pildora(acciones, "-0.5s", lambda: self._ajustar_offset_letra(-0.5))
                self._crear_pildora(acciones, "+0.5s", lambda: self._ajustar_offset_letra(0.5))
            self._crear_pildora(acciones, "Volver", lambda: self.ir(self.vista_anterior))
            return

        if v == "favoritas":
            bg_head = ui.MORADO
        elif v == "playlist":
            bg_head = ui.color_de(self._nombre_playlist_actual())
        elif v == "biblioteca":
            bg_head = ui.AZUL
        elif v == "buscar":
            bg_head = "#282828"
        else:
            bg_head = ui.ESMERALDA

        self.header.config(bg=bg_head)

        if v == "inicio":
            h = time.localtime().tm_hour
            saludo = "Buenos días" if h < 12 else ("Buenas tardes" if h < 19 else "Buenas noches")

            top_inicio = tk.Frame(self.header, bg=bg_head)
            top_inicio.pack(fill=tk.X, padx=22, pady=(16, 10))

            tk.Label(
                top_inicio, text=saludo, bg=bg_head, fg=ui.BLANCO,
                font=(ui.FUENTE_UI, 22, "bold"), anchor="w"
            ).pack(side=tk.LEFT)

            btn_mix = tk.Label(
                top_inicio, text="▶  Reproducir mix", bg=ui.VERDE, fg=ui.NEGRO,
                font=(ui.FUENTE_UI, 10, "bold"), padx=14, pady=6, cursor="hand2"
            )
            btn_mix.pack(side=tk.RIGHT)
            btn_mix.bind("<Button-1>", lambda e: self._reproducir_vista())
            btn_mix.bind("<Enter>", lambda e: btn_mix.config(bg=ui.VERDE_HOVER))
            btn_mix.bind("<Leave>", lambda e: btn_mix.config(bg=ui.VERDE))

            grid = tk.Frame(self.header, bg=bg_head)
            grid.pack(fill=tk.X, padx=22, pady=(0, 12))

            tiles = [
                ("Canciones que te gustan", lambda: self.ir(("favoritas",)), ui.MORADO, "♥"),
                ("Descargas offline", lambda: self._ir_biblioteca_filtro("descargadas"), ui.VERDE, "↓"),
                ("Archivos locales", lambda: self._ir_biblioteca_filtro("locales"), ui.AZUL, "♪"),
            ]
            if self.playlists:
                p0 = self.playlists[0]
                tiles.append((p0["nombre"], lambda pid=p0["id"]: self.ir(("playlist", pid)), ui.color_de(p0["nombre"]), p0["nombre"][:1].upper()))
            else:
                tiles.append(("Buscar en internet", lambda: self.ir(("buscar",)), "#D84000", "⌕"))

            for i, (nombre, accion, col, letra) in enumerate(tiles):
                grid.columnconfigure(i, weight=1, uniform="tile")
                card = tk.Frame(grid, bg=ui.TARJETA, cursor="hand2")
                card.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 8, 0))

                b = tk.Label(card, text=letra, bg=col, fg=ui.BLANCO, font=(ui.FUENTE_UI, 13, "bold"), width=4, pady=10)
                b.pack(side=tk.LEFT)
                t = tk.Label(card, text=nombre, bg=ui.TARJETA, fg=ui.BLANCO, font=(ui.FUENTE_UI, 10, "bold"), anchor="w", padx=10)
                t.pack(side=tk.LEFT, fill=tk.X, expand=True)

                for w in (card, b, t):
                    w.bind("<Button-1>", lambda e, fn=accion: fn())
                    w.bind("<Enter>", lambda e, c=card, l=t: [c.config(bg=ui.ACTIVO), l.config(bg=ui.ACTIVO)])
                    w.bind("<Leave>", lambda e, c=card, l=t: [c.config(bg=ui.TARJETA), l.config(bg=ui.TARJETA)])

            chips_wrap = tk.Frame(self.header, bg=bg_head)
            chips_wrap.pack(fill=tk.X, padx=22, pady=(0, 14))

            for clave_f, nom_f in FEEDS_INICIO:
                activo_f = (self.feed_actual == clave_f)
                chip = tk.Label(
                    chips_wrap, text=nom_f,
                    bg=ui.BLANCO if activo_f else "#1E3A2A",
                    fg=ui.NEGRO if activo_f else ui.BLANCO,
                    font=(ui.FUENTE_UI, 9, "bold"), padx=11, pady=4, cursor="hand2"
                )
                chip.pack(side=tk.LEFT, padx=(0, 6))
                chip.bind("<Button-1>", lambda e, cf=clave_f: self._seleccionar_feed_inicio(cf))
            return

        if v == "buscar":
            tk.Label(
                self.header, text="Buscar", bg=bg_head, fg=ui.BLANCO,
                font=(ui.FUENTE_UI, 24, "bold"), anchor="w"
            ).pack(fill=tk.X, padx=22, pady=(16, 10))

            fila_busq = tk.Frame(self.header, bg=bg_head)
            fila_busq.pack(fill=tk.X, padx=22, pady=(0, 10))

            search_wrap = tk.Frame(fila_busq, bg=ui.TARJETA, padx=12, pady=8)
            search_wrap.pack(side=tk.LEFT)

            tk.Label(
                search_wrap, image=self.nav_icons["buscar"]["tarjeta"],
                bg=ui.TARJETA, bd=0
            ).pack(side=tk.LEFT, padx=(0, 10))

            entry = tk.Entry(
                search_wrap, textvariable=self.busqueda_var, bg=ui.TARJETA, fg=ui.BLANCO,
                insertbackground=ui.BLANCO, relief=tk.FLAT, font=(ui.FUENTE_UI, 12), width=38
            )
            entry.pack(side=tk.LEFT)
            entry.focus_set()
            entry.bind("<KeyRelease>", self._on_search_key)
            entry.bind("<Return>", lambda e: self._ejecutar_busqueda_online() if self.modo_busqueda == "internet" else None)

            if self.modo_busqueda == "internet":
                btn_go = tk.Label(
                    fila_busq, text="Buscar", bg=ui.VERDE, fg=ui.NEGRO,
                    font=(ui.FUENTE_UI, 10, "bold"), padx=16, pady=8, cursor="hand2"
                )
                btn_go.pack(side=tk.LEFT, padx=(10, 0))
                btn_go.bind("<Button-1>", lambda e: self._ejecutar_busqueda_online())
                btn_go.bind("<Enter>", lambda e: btn_go.config(bg=ui.VERDE_HOVER))
                btn_go.bind("<Leave>", lambda e: btn_go.config(bg=ui.VERDE))

            tabs = tk.Frame(self.header, bg=bg_head)
            tabs.pack(fill=tk.X, padx=22, pady=(0, 14))

            for clave_m, etiqueta_m in (("internet", "En internet"), ("local", "En tu biblioteca / local")):
                activo_m = (self.modo_busqueda == clave_m)
                pill = tk.Label(
                    tabs, text=etiqueta_m,
                    bg=ui.BLANCO if activo_m else ui.TARJETA,
                    fg=ui.NEGRO if activo_m else ui.BLANCO,
                    font=(ui.FUENTE_UI, 9, "bold"), padx=14, pady=5, cursor="hand2"
                )
                pill.pack(side=tk.LEFT, padx=(0, 8))
                pill.bind("<Button-1>", lambda e, m=clave_m: self._cambiar_modo_busqueda(m))
            return

        if v == "favoritas":
            titulo, etiqueta, letra = "Canciones que te gustan", "LISTA", "♥"
        elif v == "playlist":
            titulo = self._nombre_playlist_actual()
            etiqueta, letra = "PLAYLIST", (titulo[:1] or "P").upper()
        else:
            titulos_bib = {
                "guardadas": "Tu biblioteca",
                "descargadas": "Descargas offline",
                "locales": "Archivos locales"
            }
            titulo = titulos_bib.get(self.filtro_biblioteca, "Tu biblioteca")
            etiqueta, letra = "BIBLIOTECA", "♪"

        top_box = tk.Frame(self.header, bg=bg_head)
        top_box.pack(fill=tk.X, padx=22, pady=(18, 12))

        cover = tk.Label(
            top_box, text=letra, bg="#141414" if v != "favoritas" else "#3B267D",
            fg=ui.BLANCO, font=(ui.FUENTE_UI, 28, "bold"), width=4, height=2
        )
        cover.pack(side=tk.LEFT, padx=(0, 18))

        meta = tk.Frame(top_box, bg=bg_head)
        meta.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(meta, text=etiqueta, bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 9, "bold"), anchor="w").pack(fill=tk.X)
        tk.Label(meta, text=titulo, bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 24, "bold"), anchor="w").pack(fill=tk.X)

        acciones = tk.Frame(meta, bg=bg_head)
        acciones.pack(fill=tk.X, pady=(8, 0))

        tk.Label(acciones, text=f"{len(self.lista)} canciones", bg=bg_head, fg=ui.BLANCO, font=(ui.FUENTE_UI, 10)).pack(side=tk.LEFT, padx=(0, 16))

        btn_play_all = tk.Label(
            acciones, text="▶", bg=ui.VERDE, fg=ui.NEGRO,
            font=(ui.FUENTE_UI, 11, "bold"), width=3, pady=4, cursor="hand2"
        )
        btn_play_all.pack(side=tk.LEFT, padx=(0, 12))
        btn_play_all.bind("<Button-1>", lambda e: self._reproducir_vista())
        btn_play_all.bind("<Enter>", lambda e: btn_play_all.config(bg=ui.VERDE_HOVER))
        btn_play_all.bind("<Leave>", lambda e: btn_play_all.config(bg=ui.VERDE))

        if v == "biblioteca":
            for f_key, f_nom in (("guardadas", "Todo guardado"), ("descargadas", "Descargas"), ("locales", "Locales")):
                activo_f = (self.filtro_biblioteca == f_key)
                pill = tk.Label(
                    acciones, text=f_nom,
                    bg=ui.BLANCO if activo_f else ui.TARJETA,
                    fg=ui.NEGRO if activo_f else ui.BLANCO,
                    font=(ui.FUENTE_UI, 9, "bold"), padx=11, pady=5, cursor="hand2"
                )
                pill.pack(side=tk.LEFT, padx=3)
                pill.bind("<Button-1>", lambda e, fk=f_key: self._ir_biblioteca_filtro(fk))

            if self.filtro_biblioteca == "locales":
                self._crear_pildora(acciones, "+ Archivos", self.agregar_archivos)
                self._crear_pildora(acciones, "+ Carpeta", self.agregar_carpeta)

        if v == "playlist":
            self._crear_pildora(acciones, "+ Archivos locales", self.agregar_archivos)
            self._crear_pildora(acciones, "Eliminar playlist", lambda: self._borrar_playlist(self.vista[1]))

    def _crear_pildora(self, parent, texto, cmd):
        btn = tk.Label(
            parent, text=texto, bg=ui.TARJETA, fg=ui.BLANCO,
            font=(ui.FUENTE_UI, 9, "bold"), padx=10, pady=5, cursor="hand2"
        )
        btn.pack(side=tk.LEFT, padx=3)
        btn.bind("<Button-1>", lambda e: cmd())
        btn.bind("<Enter>", lambda e: btn.config(bg=ui.ACTIVO))
        btn.bind("<Leave>", lambda e: btn.config(bg=ui.TARJETA))

    # ------------------------------------------------------------
    #  LISTA VIRTUALIZADA (Dibuja solo las filas visibles)
    # ------------------------------------------------------------
    def _actualizar_scroll_y_dibujar(self):
        w = max(400, self.canvas_lista.winfo_width())
        h = max(100, self.canvas_lista.winfo_height())

        self.lbl_col_fav.place(x=w - 34, y=6, anchor="n")
        self.lbl_col_dl.place(x=w - 72, y=6, anchor="n")
        self.lbl_col_dur.place(x=w - 112, y=6, anchor="ne")
        self.lbl_col_tag.place(x=w - 185, y=6, anchor="ne")

        total_h = max(h, len(self.lista) * ALTO_FILA + 8)
        self.canvas_lista.configure(scrollregion=(0, 0, w, total_h))
        self._dibujar_lista_visible()

    def _recortar(self, texto, max_chars):
        txt = str(texto or "")
        return txt if len(txt) <= max_chars else txt[: max(1, max_chars - 1)] + "…"

    def _dibujar_lista_visible(self):
        if self.vista[0] == "letra":
            return

        cv = self.canvas_lista
        cv.delete("all")

        w = max(400, cv.winfo_width())
        h = max(100, cv.winfo_height())

        if (self.vista[0] == "inicio" and self.cargando_feed) or (
            self.vista[0] == "buscar" and self.modo_busqueda == "internet" and self.buscando_web
        ):
            cv.create_text(
                w // 2, 75, text="Cargando música...", fill=ui.VERDE,
                font=(ui.FUENTE_UI, 11, "bold")
            )
            return

        if not self.lista:
            if self.vista[0] == "buscar":
                q = self.busqueda_var.get().strip()
                if self.modo_busqueda == "internet":
                    msg = (
                        f"Sin resultados para '{q}'" if q
                        else "Escribe una canción o artista y presiona Enter para buscar en internet"
                    )
                else:
                    msg = f"No se encontraron resultados guardados para '{q}'" if q else "Busca canciones guardadas o locales"
            elif self.vista[0] == "biblioteca" and self.filtro_biblioteca == "locales":
                msg = "No tienes archivos locales importados. Usa '+ Archivos' o '+ Carpeta' arriba si deseas añadir MP3/FLAC locales."
            elif self.vista[0] == "biblioteca" and self.filtro_biblioteca == "descargadas":
                msg = "Aún no has descargado canciones. Pulsa el ícono de descarga en cualquier canción online para guardarla offline."
            else:
                msg = "Aún no tienes canciones guardadas. Busca música en internet y pulsa '♥' o descarga."
            cv.create_text(
                w // 2, 75, text=msg, fill=ui.GRIS,
                font=(ui.FUENTE_UI, 11), width=max(260, w - 80)
            )
            return

        top_y = cv.canvasy(0)
        bot_y = top_y + h
        primero = max(0, int(top_y // ALTO_FILA))
        ultimo = min(len(self.lista) - 1, int(bot_y // ALTO_FILA) + 1)

        actual_id = self.backend.actual["id"] if self.backend.actual else None
        actual_fid = self.backend.actual.get("fuente_id", "") if self.backend.actual else ""

        x_fav = w - 34
        x_dl = w - 72
        x_dur = w - 112
        x_tag = w - 185
        max_chars = max(14, int((x_tag - 235) // 7))

        for i in range(primero, ultimo + 1):
            c = self.lista[i]
            y0 = i * ALTO_FILA + 2
            y1 = y0 + ALTO_FILA - 2
            yc = (y0 + y1) // 2

            es_actual = (
                (c.get("id") is not None and c["id"] == actual_id)
                or (actual_fid and c.get("fuente_id") == actual_fid)
            )
            es_sel = (c.get("id") is not None and c["id"] == self.sel_id)
            es_hover = (i == self.hover_idx)

            if es_hover:
                bg_fila = ui.HOVER
            elif es_sel or es_actual:
                bg_fila = ui.ACTIVO
            else:
                bg_fila = ui.FONDO

            if bg_fila != ui.FONDO:
                cv.create_rectangle(6, y0, w - 6, y1, fill=bg_fila, outline="")

            cv.create_text(
                24, yc,
                text="▶" if es_actual else str(i + 1),
                fill=ui.VERDE if es_actual else ui.GRIS,
                font=(ui.FUENTE_UI, 10, "bold")
            )

            cv.create_rectangle(48, yc - 16, 80, yc + 16, fill=ui.color_de(c["titulo"]), outline="")
            cv.create_text(
                64, yc,
                text=(c["titulo"][:1] or "?").upper(),
                fill=ui.BLANCO,
                font=(ui.FUENTE_UI, 11, "bold")
            )

            cv.create_text(
                92, yc - 9,
                text=self._recortar(c["titulo"], max_chars),
                fill=ui.VERDE if es_actual else ui.BLANCO,
                font=(ui.FUENTE_UI, 10, "bold"),
                anchor="w"
            )

            cv.create_text(
                92, yc + 10,
                text=self._recortar(c["artista"], max_chars + 4),
                fill=ui.GRIS,
                font=(ui.FUENTE_UI, 9),
                anchor="w"
            )

            origen = c.get("origen", "local")
            if origen == "descargada":
                tag_txt, tag_col = "DESCARGADA", ui.VERDE
            elif origen == "local":
                tag_txt, tag_col = "LOCAL", ui.GRIS
            else:
                tag_txt, tag_col = "ONLINE", "#7EC89B"

            cv.create_text(
                x_tag, yc,
                text=tag_txt,
                fill=tag_col,
                font=(ui.FUENTE_UI, 8, "bold"),
                anchor="e"
            )

            cv.create_text(
                x_dur, yc,
                text=ui.fmt(c["duracion"]),
                fill=ui.GRIS,
                font=(ui.FUENTE_UI, 10),
                anchor="e"
            )

            fid_clave = c.get("fuente_id") or c.get("id")
            pal_dl = self.dl_icons[bg_fila]
            if fid_clave in self.descargando_ids:
                img_dl = pal_dl["cargando"][self.dl_anim_step % 8]
            elif origen in ("descargada", "local"):
                img_dl = pal_dl["completado"]
            else:
                img_dl = pal_dl["hover" if es_hover else "normal"]

            cv.create_image(x_dl, yc, image=img_dl)

            cv.create_text(
                x_fav, yc,
                text="♥" if c["favorita"] else "♡",
                fill=ui.VERDE if c["favorita"] else ui.GRIS,
                font=(ui.FUENTE_UI, 12)
            )

    def _indice_en_y(self, y_widget):
        if not self.lista:
            return None
        y_canvas = self.canvas_lista.canvasy(y_widget)
        idx = int(y_canvas // ALTO_FILA)
        return idx if 0 <= idx < len(self.lista) else None

    def _on_lista_motion(self, e):
        idx = self._indice_en_y(e.y)
        self.canvas_lista.config(cursor="hand2" if idx is not None else "")
        if idx != self.hover_idx:
            self.hover_idx = idx
            self._dibujar_lista_visible()

        if idx is not None and 0 <= idx < len(self.lista):
            w = max(400, self.canvas_lista.winfo_width())
            item = self.lista[idx]
            if e.x >= (w - 54):
                txt = "Quitar de Me gusta" if item.get("favorita") else "Agregar a Me gusta"
                self.tip_lista.programar(("fav", idx), e.x_root, e.y_root, txt)
                return
            if e.x >= (w - 94):
                fid_clave = item.get("fuente_id") or item.get("id")
                if fid_clave in self.descargando_ids:
                    txt = "Descargando..."
                elif item.get("origen") in ("descargada", "local"):
                    txt = "Disponible sin conexión"
                else:
                    txt = "Descargar offline"
                self.tip_lista.programar(("dl", idx), e.x_root, e.y_root, txt)
                return

        self.tip_lista.ocultar()

    def _on_lista_leave(self, _):
        self.canvas_lista.config(cursor="")
        self.tip_lista.ocultar()
        if self.hover_idx is not None:
            self.hover_idx = None
            self._dibujar_lista_visible()

    def _on_lista_click(self, e):
        idx = self._indice_en_y(e.y)
        if idx is None:
            return
        self.tip_lista.ocultar()
        w = max(400, self.canvas_lista.winfo_width())
        item = self.lista[idx]
        if e.x >= (w - 54):
            cid = self.backend.asegurar_en_bd(item, guardada=1)
            if cid is not None:
                self._toggle_favorita(cid)
        elif e.x >= (w - 94):
            self._descargar_cancion_online(item)
        else:
            self._reproducir_fila(idx)

    def _on_lista_right_click(self, e):
        idx = self._indice_en_y(e.y)
        if idx is not None:
            self._menu_cancion(e, idx)

    def _reproducir_fila(self, idx, abrir_letra=False):
        if 0 <= idx < len(self.lista):
            cid = self.backend.asegurar_en_bd(self.lista[idx], guardada=0)
            self.sel_id = cid
            self._dibujar_lista_visible()
            if self.vista[0] == "buscar":
                ok, err = self.backend.reproducir_cola([self.lista[idx]], 0)
            else:
                ok, err = self.backend.reproducir_cola(self.lista, idx)
            if not ok and err:
                self.aviso(err)
            elif ok and abrir_letra:
                self.ir(("letra",))

    def _on_search_key(self, e):
        if self.modo_busqueda != "local":
            return
        if self.search_job:
            self.root.after_cancel(self.search_job)
        self.search_job = self.root.after(120, self._filtrar_busqueda)

    def _filtrar_busqueda(self):
        self.search_job = None
        self.hover_idx = None
        self.lista = self.backend.db.listar("buscar", texto=self.busqueda_var.get())
        self.canvas_lista.yview_moveto(0)
        self._actualizar_scroll_y_dibujar()

    def _reproducir_vista(self):
        if self.lista:
            idx = random.randrange(len(self.lista)) if self.backend.shuffle else 0
            ok, err = self.backend.reproducir_cola(self.lista, idx)
            if not ok and err:
                self.aviso(err)

    def reproducir_desde_barra(self):
        if self.backend.actual:
            self.backend.alternar_pausa()
            self._actualizar_barra_inferior()
            return
        lista = self.lista or self.backend.db.listar("guardadas")
        if not lista:
            self.aviso("Busca una canción en internet para empezar")
            return
        idx = next((i for i, c in enumerate(lista) if c.get("id") == self.sel_id), 0)
        if self.vista[0] == "buscar" and self.lista:
            ok, err = self.backend.reproducir_cola([lista[idx]], 0)
        else:
            ok, err = self.backend.reproducir_cola(lista, idx)
        if not ok and err:
            self.aviso(err)

    def _toggle_favorita(self, cid):
        self.backend.db.alternar_favorita(cid)
        self.recargar()

    def _toggle_fav_actual(self):
        if self.backend.actual:
            self._toggle_favorita(self.backend.actual["id"])

    def _toggle_shuffle(self):
        self.backend.shuffle = not self.backend.shuffle
        self._refrescar_estados_controles()

    def _toggle_repeat(self):
        self.backend.repeat = (self.backend.repeat + 1) % 3
        self._refrescar_estados_controles()
        mensajes = {0: "Repetición desactivada", 1: "Repetir lista", 2: "Repetir canción actual"}
        self.aviso(mensajes[self.backend.repeat])

    def _toggle_mute(self):
        self.backend.silencio = not self.backend.silencio
        self.backend.aplicar_volumen()
        self.slider_vol.set_valor(0 if self.backend.silencio else self.backend.volumen)
        self._refrescar_estados_controles()

    def _cambiar_volumen(self, frac):
        self.backend.volumen = frac
        self.backend.silencio = False
        self.backend.aplicar_volumen()
        self._refrescar_estados_controles()

    def _seek_progreso(self, frac):
        if self.backend.actual:
            self.backend.buscar_pos(frac * self.backend.actual["duracion"])
            self.letra_manual_hasta = 0.0
            self._actualizar_estado_letra_activa(centrar_inmediato=True)

    def _importar_rutas(self, rutas):
        self.root.config(cursor="watch")
        self.root.update_idletasks()
        try:
            nuevas = self.backend.importar(rutas)
            if self.vista[0] == "playlist":
                for r in rutas:
                    cid = self.backend.db.obtener_id_por_ruta(r)
                    if cid:
                        self.backend.db.agregar_a_playlist(self.vista[1], cid)
        finally:
            self.root.config(cursor="")
        self.recargar()
        self.aviso(f"{nuevas} archivo(s) local(es) agregado(s)" if nuevas else "No se agregó ningún archivo nuevo")

    def agregar_archivos(self):
        rutas = filedialog.askopenfilenames(
            parent=self.root, title="Selecciona canciones locales",
            filetypes=[("Audio", "*.mp3 *.wav *.ogg *.flac *.m4a *.aac *.wma *.opus *.webm")]
        )
        if rutas:
            self._importar_rutas(rutas)

    def agregar_carpeta(self):
        carpeta = filedialog.askdirectory(parent=self.root, title="Selecciona una carpeta local")
        if carpeta:
            rutas = []
            for raiz, _, archivos in os.walk(carpeta):
                for nombre in sorted(archivos):
                    rutas.append(os.path.join(raiz, nombre))
            self._importar_rutas(rutas)

    def crear_playlist(self):
        nombre = simpledialog.askstring("Nueva playlist", "Nombre de la playlist:", parent=self.root)
        if not nombre or not nombre.strip():
            return
        pid = self.backend.db.crear_playlist(nombre.strip())
        if pid is None:
            self.aviso("Ya existe una playlist con ese nombre")
        else:
            self.ir(("playlist", pid))

    def _borrar_playlist(self, pid):
        nom = next((p["nombre"] for p in self.playlists if p["id"] == pid), "")
        if messagebox.askyesno("Eliminar playlist", f"¿Eliminar la playlist '{nom}'?", parent=self.root):
            self.backend.db.eliminar_playlist(pid)
            self.recargar()

    def _eliminar_cancion(self, cid):
        c = self.backend.db.cancion(cid)
        if c and messagebox.askyesno("Eliminar", f"¿Quitar '{c['titulo']}' de tu biblioteca?", parent=self.root):
            if self.backend.actual and self.backend.actual["id"] == cid:
                self.backend.detener()
            self.backend.cola = [i for i in self.backend.cola if i != cid]
            self.backend.cola_pos = min(self.backend.cola_pos, max(0, len(self.backend.cola) - 1))
            self.backend.db.eliminar_cancion(cid)
            self.recargar()

    def _menu_cancion(self, event, idx):
        c = self.lista[idx]
        cid = self.backend.asegurar_en_bd(c, guardada=0)
        self.sel_id = cid
        self._dibujar_lista_visible()

        menu = tk.Menu(self.root, tearoff=0, bg=ui.TARJETA, fg=ui.BLANCO, activebackground=ui.HOVER, activeforeground=ui.BLANCO)
        menu.add_command(label="Reproducir", command=lambda: self._reproducir_fila(idx))
        menu.add_command(label="Ver letra", command=lambda: self._reproducir_fila(idx, abrir_letra=True))

        if c.get("origen") == "online":
            menu.add_command(label="Descargar offline", command=lambda item=c: self._descargar_cancion_online(item))

        if cid is not None:
            menu.add_command(label="Editar título y artista", command=lambda i=cid: self._editar_info_modal(i))
            menu.add_command(
                label="Quitar de Me gusta" if c["favorita"] else "Agregar a Me gusta",
                command=lambda i=cid: self._toggle_favorita(i)
            )

            if self.playlists:
                sub = tk.Menu(menu, tearoff=0, bg=ui.TARJETA, fg=ui.BLANCO, activebackground=ui.HOVER, activeforeground=ui.BLANCO)
                for pl in self.playlists:
                    sub.add_command(
                        label=pl["nombre"],
                        command=lambda pid=pl["id"], i=cid: self._agregar_a_pl(pid, i)
                    )
                menu.add_cascade(label="Agregar a playlist", menu=sub)

            if self.vista[0] == "playlist":
                menu.add_command(
                    label="Quitar de esta playlist",
                    command=lambda i=cid: self._quitar_de_pl(self.vista[1], i)
                )

            if self.vista[0] in ("biblioteca", "favoritas"):
                menu.add_separator()
                menu.add_command(label="Quitar de la biblioteca", command=lambda i=cid: self._eliminar_cancion(i))

        menu.tk_popup(event.x_root, event.y_root)

    def _menu_playlist(self, event, pid):
        menu = tk.Menu(self.root, tearoff=0, bg=ui.TARJETA, fg=ui.BLANCO, activebackground=ui.HOVER, activeforeground=ui.BLANCO)
        menu.add_command(label="Eliminar playlist", command=lambda: self._borrar_playlist(pid))
        menu.tk_popup(event.x_root, event.y_root)

    def _agregar_a_pl(self, pid, cid):
        self.backend.db.agregar_a_playlist(pid, cid)
        self.recargar()
        self.aviso("Agregada a la playlist")

    def _quitar_de_pl(self, pid, cid):
        self.backend.db.quitar_de_playlist(pid, cid)
        self.recargar()

    def aviso(self, texto):
        self.lbl_toast.config(text=texto)
        self.lbl_toast.place(relx=0.5, rely=1.0, y=-104, anchor="s")
        if self.toast_job:
            self.root.after_cancel(self.toast_job)
        self.toast_job = self.root.after(2800, self.lbl_toast.place_forget)

    def _texto_tip_descarga_actual(self):
        c = self.backend.actual
        if not c:
            return "Descargar offline"
        fid_clave = c.get("fuente_id") or c.get("id")
        if fid_clave in self.descargando_ids:
            return "Descargando..."
        if c.get("origen") in ("descargada", "local"):
            return "Disponible sin conexión"
        return "Descargar offline"

    def _texto_tip_fav_actual(self):
        c = self.backend.actual
        if not c:
            return "Agregar a Me gusta"
        return "Quitar de Me gusta" if c.get("favorita") else "Agregar a Me gusta"

    def _texto_tip_repeat(self):
        if self.backend.repeat == 1:
            return "Repetir canción actual"
        if self.backend.repeat == 2:
            return "Desactivar repetición"
        return "Activar repetición"

    def _refrescar_estados_controles(self):
        hv = self._hover_ctrl
        ic = self.ctrl_icons

        # Play / Pausa circular
        es_play = (self.backend.actual is None or self.backend.pausado)
        clave_pp = "play" if es_play else "pause"
        self.btn_play.config(image=ic[clave_pp]["hover" if hv == "play" else "normal"])

        # Anterior y Siguiente
        self.btn_ant.config(image=ic["prev"]["hover" if hv == "prev" else "normal"])
        self.btn_sig.config(image=ic["next"]["hover" if hv == "next" else "normal"])

        # Aleatorio (Shuffle)
        if self.backend.shuffle:
            est_sh = "activo_hover" if hv == "shuffle" else "activo"
        else:
            est_sh = "hover" if hv == "shuffle" else "normal"
        self.btn_shuffle.config(image=ic["shuffle"][est_sh])

        # Repetir (0: off, 1: lista, 2: canción)
        clave_rep = "repeat_one" if self.backend.repeat == 2 else "repeat"
        if self.backend.repeat > 0:
            est_rep = "activo_hover" if hv == "repeat" else "activo"
        else:
            est_rep = "hover" if hv == "repeat" else "normal"
        self.btn_repeat.config(image=ic[clave_rep][est_rep])

        # Letra (Micrófono)
        if self.vista[0] == "letra":
            est_lyr = "activo_hover" if hv == "lyrics" else "activo"
        else:
            est_lyr = "hover" if hv == "lyrics" else "normal"
        self.btn_letra.config(image=ic["lyrics"][est_lyr])

        # Volumen / Silencio
        silenciado = (self.backend.silencio or self.backend.volumen == 0)
        clave_vol = "vol_mute" if silenciado else "vol_on"
        self.btn_mute.config(image=ic[clave_vol]["hover" if hv == "mute" else "normal"])

        for tip in getattr(self, "tips_barra", ()):
            tip.actualizar()

    def _actualizar_barra_inferior(self):
        c = self.backend.actual
        self._refrescar_estados_controles()
        pal_bar = self.dl_icons[ui.NEGRO]
        if c:
            self.lbl_now_cover.config(text=(c["titulo"][:1] or "?").upper(), bg=ui.color_de(c["titulo"]), fg=ui.BLANCO)
            self.lbl_now_titulo.config(text=self._recortar(c["titulo"], 25))
            origen = c.get("origen", "local")
            if origen == "descargada":
                art_txt = f"DESCARGADA · {c['artista']}"
            elif origen == "local":
                art_txt = f"LOCAL · {c['artista']}"
            else:
                art_txt = c["artista"]
            self.lbl_now_artista.config(text=self._recortar(art_txt, 30))
            self.btn_now_fav.config(text="♥" if c["favorita"] else "♡", fg=ui.VERDE if c["favorita"] else ui.GRIS)

            fid_clave = c.get("fuente_id") or c.get("id")
            if fid_clave in self.descargando_ids:
                self.btn_now_dl.config(image=pal_bar["cargando"][self.dl_anim_step % 8])
            elif origen in ("descargada", "local"):
                self.btn_now_dl.config(image=pal_bar["completado"])
            else:
                self.btn_now_dl.config(image=pal_bar["normal"])

            self.lbl_t_total.config(text=ui.fmt(c["duracion"]))
        else:
            self.lbl_now_cover.config(text="♪", bg=ui.TARJETA, fg=ui.GRIS)
            self.lbl_now_titulo.config(text="Elige una canción")
            self.lbl_now_artista.config(text="")
            self.btn_now_fav.config(text="♡", fg=ui.GRIS)
            self.btn_now_dl.config(image=pal_bar["normal"])
            self.lbl_t_actual.config(text="0:00")
            self.lbl_t_total.config(text="0:00")
            self.slider_prog.set_valor(0)

        for tip in getattr(self, "tips_barra", ()):
            tip.actualizar()

    def _bucle_actualizacion(self):
        c = self.backend.actual
        if c and not self.backend.pausado:
            t = self.backend.transcurrido()
            dur = c["duracion"]
            self.lbl_t_actual.config(text=ui.fmt(t))
            if dur > 0:
                self.slider_prog.set_valor(t / dur)

            if (time.monotonic() * 1000.0 - self.backend.t_play) > 500 and not self.backend.esta_ocupado():
                self.backend.siguiente(auto=True)

        if self.descargando_ids:
            self.dl_anim_step = (self.dl_anim_step + 1) % 8
            if self.vista[0] != "letra":
                self._dibujar_lista_visible()
            if c and (c.get("fuente_id") or c.get("id")) in self.descargando_ids:
                self.btn_now_dl.config(image=self.dl_icons[ui.NEGRO]["cargando"][self.dl_anim_step])

        self.root.after(250, self._bucle_actualizacion)

    def _vincular_atajos(self):
        def _en_entry(e):
            return isinstance(e.widget, (tk.Entry, tk.Text))

        self.root.bind("<space>", lambda e: None if _en_entry(e) else self.reproducir_desde_barra())
        self.root.bind("<Right>", lambda e: None if _en_entry(e) else self.backend.siguiente())
        self.root.bind("<Left>", lambda e: None if _en_entry(e) else self.backend.anterior())
        self.root.bind("<Up>", lambda e: None if _en_entry(e) else self._ajustar_vol(0.05))
        self.root.bind("<Down>", lambda e: None if _en_entry(e) else self._ajustar_vol(-0.05))
        self.root.bind("<MouseWheel>", self._on_mousewheel)

    def _ajustar_vol(self, delta):
        nuevo = max(0.0, min(1.0, self.backend.volumen + delta))
        self._cambiar_volumen(nuevo)
        self.slider_vol.set_valor(nuevo)

    def _on_mousewheel(self, e):
        x = self.root.winfo_pointerx() - self.root.winfo_rootx()
        if x < 260:
            self.canvas_side.yview_scroll(int(-1 * (e.delta / 120)), "units")
        elif self.vista[0] == "letra":
            h = max(240, self.canvas_letra.winfo_height())
            max_scroll = max(0.0, self.letra_total_h - h)
            paso = -54.0 * (e.delta / 120.0)
            self.letra_scroll_y = max(0.0, min(max_scroll, self.letra_scroll_y + paso))
            if self.letra_sincronizada:
                self.letra_manual_hasta = time.monotonic() + 3.5
            self._dibujar_canvas_letra()
        else:
            self.canvas_lista.yview_scroll(int(-1 * (e.delta / 120)), "units")
            self._dibujar_lista_visible()

    def cerrar(self):
        self.backend.detener()
        self.backend.db.cerrar()
        self.root.destroy()

    def ejecutar(self):
        self.root.mainloop()


if __name__ == "__main__":
    App().ejecutar()