#!/usr/bin/env python3
"""Controle do monitor externo (DDC/CI via ddcutil) e da tela do notebook.

Uso gráfico:   controle-monitor
Uso terminal:  controle-monitor brilho 30 | contraste 40 | rgb 50 45 40
               controle-monitor perfil Noite | controle-monitor status
               controle-monitor notebook 60      (brilho do notebook em %)
"""
import json
import os
import re
import subprocess
import sys
import threading

CONFIG_DIR = os.path.expanduser("~/.config/controle-monitor")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
BACKLIGHT = "/sys/class/backlight/intel_backlight"

# VCP codes que este monitor aceita escrever
VCP = {
    "brilho": 0x10,
    "contraste": 0x12,
    "vermelho": 0x16,
    "verde": 0x18,
    "azul": 0x1A,
    "nitidez": 0x87,
}

PERFIS_PADRAO = {
    "Padrão":  {"brilho": 50, "contraste": 50, "vermelho": 50, "verde": 50, "azul": 50, "nitidez": 10},
    "Noite":   {"brilho": 10, "contraste": 45, "vermelho": 50, "verde": 42, "azul": 30},
    "Leitura": {"brilho": 25, "contraste": 45, "vermelho": 50, "verde": 46, "azul": 40},
    "Frio":    {"vermelho": 44, "verde": 47, "azul": 50},
    "Jogo":    {"brilho": 50, "contraste": 50, "nitidez": 13},
}


# ---------------------------------------------------------------- config
def load_config():
    try:
        with open(CONFIG_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_FILE)


def perfis(cfg):
    p = dict(PERFIS_PADRAO)
    p.update(cfg.get("perfis", {}))
    return p


# ---------------------------------------------------------------- ddcutil
def _ddc(args, timeout=15):
    r = subprocess.run(["ddcutil", *args], capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout + r.stderr


def detectar_bus():
    """Acha o barramento i2c do primeiro monitor com DDC/CI válido."""
    _, out = _ddc(["detect", "--terse"], timeout=40)
    for bloco in re.split(r"\n(?=\S)", out):
        if bloco.startswith("Display"):
            m = re.search(r"/dev/i2c-(\d+)", bloco)
            nome = re.search(r"Monitor:\s*(.+)", bloco)
            if m:
                return int(m.group(1)), (nome.group(1).strip() if nome else "Monitor")
    return None, None


def ler(bus, codigo):
    """Retorna (atual, máximo) ou None."""
    rc, out = _ddc(["--bus", str(bus), "getvcp", f"{codigo:02X}", "--terse"])
    m = re.search(r"VCP [0-9A-F]+ C (\d+) (\d+)", out)
    if m:
        return int(m.group(1)), int(m.group(2))
    if re.search(r"VCP [0-9A-F]+ SNC", out):
        # valor "não contínuo" (ex.: nitidez): pega atual/máximo do modo verbose
        _, out = _ddc(["--bus", str(bus), "--verbose", "getvcp", f"{codigo:02X}"])
        m = re.search(r"max_val=(\d+).*?cur_val=(\d+)", out)
        if m:
            return int(m.group(2)), int(m.group(1))
    return None


def escrever(bus, codigo, valor):
    rc, out = _ddc(["--bus", str(bus), "--noverify", "setvcp", f"{codigo:02X}", str(int(valor))])
    return rc == 0


def obter_bus(cfg, forcar=False):
    bus = cfg.get("bus")
    if bus is not None and not forcar and ler(bus, VCP["brilho"]):
        return bus, cfg.get("nome", "Monitor")
    bus, nome = detectar_bus()
    if bus is not None:
        cfg["bus"], cfg["nome"] = bus, nome
        save_config(cfg)
    return bus, nome


# ---------------------------------------------------------------- notebook
def notebook_max():
    try:
        return int(open(os.path.join(BACKLIGHT, "max_brightness")).read())
    except OSError:
        return None


def notebook_ler_pct():
    mx = notebook_max()
    if not mx:
        return None
    return round(int(open(os.path.join(BACKLIGHT, "brightness")).read()) * 100 / mx)


def notebook_definir_pct(pct):
    """Usa o logind (não precisa de root) para mudar o backlight."""
    mx = notebook_max()
    if not mx:
        return False
    valor = max(1, round(mx * max(1, min(100, pct)) / 100))
    r = subprocess.run(
        ["gdbus", "call", "--system", "--dest", "org.freedesktop.login1",
         "--object-path", "/org/freedesktop/login1/session/auto",
         "--method", "org.freedesktop.login1.Session.SetBrightness",
         "backlight", os.path.basename(BACKLIGHT), str(valor)],
        capture_output=True, text=True)
    return r.returncode == 0


# ---------------------------------------------------------------- CLI
def cli(argv):
    cfg = load_config()
    cmd = argv[0].lower()
    if cmd == "notebook":
        ok = notebook_definir_pct(int(argv[1]))
        print("ok" if ok else "falhou")
        return 0 if ok else 1
    bus, nome = obter_bus(cfg)
    if bus is None:
        print("Monitor com DDC/CI não encontrado (você está no grupo i2c? faça logout/login).")
        return 1
    if cmd == "status":
        print(f"{nome} (i2c-{bus})")
        for k, c in VCP.items():
            v = ler(bus, c)
            print(f"  {k:10s} {v[0] if v else '?'}" + (f" / {v[1]}" if v and v[1] else ""))
        print(f"  notebook   {notebook_ler_pct()}%")
        return 0
    if cmd in ("brilho", "contraste", "nitidez", "vermelho", "verde", "azul"):
        arg = argv[1]
        if arg[0] in "+-":
            atual = ler(bus, VCP[cmd])
            if not atual:
                return 1
            mx = atual[1] or 100
            valor = max(0, min(mx, atual[0] + int(arg)))
        else:
            valor = int(arg)
        return 0 if escrever(bus, VCP[cmd], valor) else 1
    if cmd == "rgb":
        for k, v in zip(("vermelho", "verde", "azul"), argv[1:4]):
            escrever(bus, VCP[k], int(v))
        return 0
    if cmd == "perfil":
        p = perfis(cfg).get(" ".join(argv[1:]))
        if not p:
            print("Perfis:", ", ".join(perfis(cfg)))
            return 1
        for k, v in p.items():
            escrever(bus, VCP[k], v)
        return 0
    print(__doc__)
    return 1


# ---------------------------------------------------------------- GUI
def gui():
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, GLib, Gtk

    class Escritor(threading.Thread):
        """Fila que só manda o valor mais recente de cada VCP (sliders rápidos)."""

        def __init__(self):
            super().__init__(daemon=True)
            self.bus = None
            self.pendente = {}
            self.cv = threading.Condition()

        def pedir(self, codigo, valor):
            with self.cv:
                self.pendente[codigo] = valor
                self.cv.notify()

        def run(self):
            while True:
                with self.cv:
                    while not self.pendente:
                        self.cv.wait()
                    codigo, valor = self.pendente.popitem()
                if self.bus is not None:
                    escrever(self.bus, codigo, valor)

    class Janela(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title="Controle do Monitor")
            self.set_default_size(460, 720)
            self.cfg = load_config()
            self.escritor = Escritor()
            self.escritor.start()
            self.escalas = {}
            self.carregando = True

            self.toast = Adw.ToastOverlay()
            tv = Adw.ToolbarView()
            header = Adw.HeaderBar()
            btn_refresh = Gtk.Button(icon_name="view-refresh-symbolic", tooltip_text="Detectar de novo")
            btn_refresh.connect("clicked", lambda *_: self.iniciar(forcar=True))
            header.pack_start(btn_refresh)
            tv.add_top_bar(header)

            self.pagina = Adw.PreferencesPage()
            tv.set_content(self.pagina)
            self.toast.set_child(tv)
            self.set_content(self.toast)

            # --- monitor externo
            self.g_mon = Adw.PreferencesGroup(title="Monitor externo", description="Detectando…")
            self.pagina.add(self.g_mon)
            for chave, icone in (("brilho", "display-brightness-symbolic"),
                                 ("contraste", "view-reveal-symbolic"),
                                 ("nitidez", "find-location-symbolic")):
                self.g_mon.add(self._linha(chave, icone))

            # --- cor
            g_cor = Adw.PreferencesGroup(title="Cor", description="Ganho de cada canal (50 = original)")
            self.pagina.add(g_cor)
            row_temp = Adw.ActionRow(title="Temperatura", subtitle="Quente ← → Frio")
            self.temp = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, -100, 100, 1)
            self.temp.set_hexpand(True)
            self.temp.set_draw_value(False)
            self.temp.add_mark(0, Gtk.PositionType.BOTTOM, None)
            self.temp.connect("value-changed", self._temp_mudou)
            row_temp.add_suffix(self.temp)
            g_cor.add(row_temp)
            for chave in ("vermelho", "verde", "azul"):
                g_cor.add(self._linha(chave, None))

            # --- perfis
            self.g_perf = Adw.PreferencesGroup(title="Perfis")
            btn_salvar = Gtk.Button(icon_name="document-save-symbolic", tooltip_text="Salvar ajustes atuais como perfil",
                                    valign=Gtk.Align.CENTER)
            btn_salvar.add_css_class("flat")
            btn_salvar.connect("clicked", self._salvar_perfil)
            self.g_perf.set_header_suffix(btn_salvar)
            self.pagina.add(self.g_perf)
            self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=4,
                                    column_spacing=6, row_spacing=6, homogeneous=True)
            self.g_perf.add(self.flow)
            self._montar_perfis()

            # --- notebook
            if notebook_max():
                g_nb = Adw.PreferencesGroup(title="Tela do notebook")
                self.pagina.add(g_nb)
                row = Adw.ActionRow(title="Brilho")
                row.add_prefix(Gtk.Image(icon_name="computer-symbolic"))
                self.nb = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 1, 100, 1)
                self.nb.set_hexpand(True)
                self.nb.set_value(notebook_ler_pct() or 100)
                self.nb.set_value_pos(Gtk.PositionType.RIGHT)
                self.nb.set_format_value_func(lambda s, v: f"{int(v)}%")
                self._nb_timer = None
                self.nb.connect("value-changed", self._nb_mudou)
                row.add_suffix(self.nb)
                g_nb.add(row)

            self.iniciar()

        # -- construção
        def _linha(self, chave, icone):
            row = Adw.ActionRow(title=chave.capitalize())
            if icone:
                row.add_prefix(Gtk.Image(icon_name=icone))
            else:
                cor = {"vermelho": "#e01b24", "verde": "#2ec27e", "azul": "#3584e4"}[chave]
                dot = Gtk.Label(label="●")
                dot.set_markup(f'<span foreground="{cor}">●</span>')
                row.add_prefix(dot)
            s = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
            s.set_hexpand(True)
            s.set_value_pos(Gtk.PositionType.RIGHT)
            s.set_digits(0)
            s.set_sensitive(False)
            s.connect("value-changed", self._mudou, chave)
            row.add_suffix(s)
            self.escalas[chave] = s
            return row

        def _montar_perfis(self):
            while (c := self.flow.get_first_child()):
                self.flow.remove(c)
            for nome in perfis(self.cfg):
                b = Gtk.Button(label=nome)
                b.connect("clicked", self._aplicar_perfil, nome)
                if nome in self.cfg.get("perfis", {}) and nome not in PERFIS_PADRAO:
                    g = Gtk.GestureClick(button=3)
                    g.connect("pressed", lambda *_a, n=nome: self._apagar_perfil(n))
                    b.add_controller(g)
                    b.set_tooltip_text("Clique direito para apagar")
                self.flow.append(b)

        # -- leitura inicial em thread
        def iniciar(self, forcar=False):
            self.carregando = True
            for s in self.escalas.values():
                s.set_sensitive(False)
            self.g_mon.set_description("Detectando…")

            def trabalho():
                bus, nome = obter_bus(self.cfg, forcar)
                valores = {}
                if bus is not None:
                    for k, c in VCP.items():
                        valores[k] = ler(bus, c)
                GLib.idle_add(self._pronto, bus, nome, valores)

            threading.Thread(target=trabalho, daemon=True).start()

        def _pronto(self, bus, nome, valores):
            self.escritor.bus = bus
            if bus is None:
                self.g_mon.set_description("Nenhum monitor com DDC/CI encontrado. Se acabou de entrar no grupo "
                                           "i2c, faça logout e login. Confira também se DDC/CI está ligado no menu do monitor.")
                return False
            self.g_mon.set_description(f"{nome} · i2c-{bus}")
            for k, v in valores.items():
                s = self.escalas[k]
                if v:
                    atual, mx = v
                    s.set_range(0, mx or 100)
                    s.set_value(atual)
                    s.set_sensitive(True)
            self._sincronizar_temp()
            self.carregando = False
            return False

        # -- eventos
        def _mudou(self, s, chave):
            if not self.carregando:
                self.escritor.pedir(VCP[chave], int(s.get_value()))

        def _temp_mudou(self, s):
            if self.carregando or getattr(self, "_temp_lock", False):
                return
            t = s.get_value() / 100.0  # -1 quente .. +1 frio
            if t < 0:
                r, g, b = 50, 50 + 12 * t, 50 + 30 * t
            else:
                r, g, b = 50 - 15 * t, 50 - 5 * t, 50
            self._temp_lock = True
            for k, v in (("vermelho", r), ("verde", g), ("azul", b)):
                self.escalas[k].set_value(round(v))
            self._temp_lock = False

        def _sincronizar_temp(self):
            r = self.escalas["vermelho"].get_value()
            b = self.escalas["azul"].get_value()
            if b < 50:
                t = (b - 50) / 30
            elif r < 50:
                t = (50 - r) / 15
            else:
                t = 0
            self._temp_lock = True
            self.temp.set_value(max(-1, min(1, t)) * 100)
            self._temp_lock = False

        def _aplicar_perfil(self, _b, nome):
            for k, v in perfis(self.cfg)[nome].items():
                self.escalas[k].set_value(v)
            self._sincronizar_temp()
            self.toast.add_toast(Adw.Toast(title=f"Perfil “{nome}” aplicado", timeout=2))

        def _salvar_perfil(self, _b):
            dlg = Adw.AlertDialog(heading="Salvar perfil", body="Nome do perfil com os ajustes atuais:")
            entry = Gtk.Entry(placeholder_text="Ex.: Filme")
            dlg.set_extra_child(entry)
            dlg.add_response("cancel", "Cancelar")
            dlg.add_response("save", "Salvar")
            dlg.set_response_appearance("save", Adw.ResponseAppearance.SUGGESTED)
            dlg.set_default_response("save")
            entry.connect("activate", lambda *_: dlg.response("save"))

            def resp(_d, r):
                nome = entry.get_text().strip()
                if r == "save" and nome:
                    self.cfg.setdefault("perfis", {})[nome] = {
                        k: int(s.get_value()) for k, s in self.escalas.items() if s.get_sensitive()}
                    save_config(self.cfg)
                    self._montar_perfis()
                    self.toast.add_toast(Adw.Toast(title=f"Perfil “{nome}” salvo", timeout=2))

            dlg.connect("response", resp)
            dlg.present(self)

        def _apagar_perfil(self, nome):
            self.cfg.get("perfis", {}).pop(nome, None)
            save_config(self.cfg)
            self._montar_perfis()
            self.toast.add_toast(Adw.Toast(title=f"Perfil “{nome}” apagado", timeout=2))

        def _nb_mudou(self, s):
            if self._nb_timer:
                GLib.source_remove(self._nb_timer)

            def aplicar():
                self._nb_timer = None
                threading.Thread(target=notebook_definir_pct, args=(int(s.get_value()),), daemon=True).start()
                return False

            self._nb_timer = GLib.timeout_add(60, aplicar)

    app = Adw.Application(application_id="io.github.luis.ControleMonitor")
    app.connect("activate", lambda a: (a.get_active_window() or Janela(a)).present())
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli(sys.argv[1:]))
    sys.exit(gui())
