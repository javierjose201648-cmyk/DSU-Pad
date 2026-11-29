"""Dos jugadores a la vez: dos dispositivos DSU (simulados), dos motores, dos controles.

Las pruebas con XInput necesitan ViGEmBus (se saltan sin él). Ninguna usa teléfonos reales.
"""
import ctypes
import sys
import time

import pytest

from app.core import jugadores as J
from app.core import perfiles as PF
from app.core import salidas as S
from app.core.motor import CONECTADO
from app.tests.simulador import SimuladorApp


def _perfil(**salidas):
    p = PF.perfil_por_defecto("lado")
    p["salidas"] = {"ds4": False, "xbox": False, "dsu": False, "dsu_puerto": 0}
    p["salidas"].update(salidas)
    return p


def _esperar(cond, seg=5.0):
    fin = time.monotonic() + seg
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(0.02)
    return False


# ------------------------------------------------------------------ ajustes
def test_conf_jugador_1_usa_las_claves_de_siempre():
    a = dict(PF.AJUSTES_DEFAULT, ip="10.0.0.5")
    assert J.conf_jugador(a, 0) is a
    c2 = J.conf_jugador(a, 1)
    assert c2 == {"ip": "", "puerto": 26760, "recientes": [], "perfil_por_defecto": None,
                  "conectar_al_abrir": False}
    c2["ip"] = "10.0.0.6"
    assert a["jugador2"]["ip"] == "10.0.0.6"          # dict vivo: se guarda con ajustes.json
    assert [c["ip"] for c in J.confs(a)] == ["10.0.0.5", "10.0.0.6"]
    # ajustes.json de versiones viejas (sin jugador2) o dañado
    a["jugador2"] = "basura"
    assert J.conf_jugador(a, 1)["puerto"] == 26760


def test_puerto_dsu_por_jugador():
    p = _perfil(dsu=True, dsu_puerto=26761)
    assert [J.puerto_dsu(p, i) for i in range(2)] == [26761, 26762]
    assert J.puerto_dsu(_perfil(dsu_puerto=0), 1) == 0


def test_avisos():
    j1, j2 = J.Jugador(0, _perfil(xbox=True)), J.Jugador(1, _perfil(xbox=True))
    assert J.avisos([j1, j2], [("10.0.0.5", 26760), ("10.0.0.6", 26760)]) == []
    assert J.avisos([j1, j2], [("10.0.0.5", 26760), None]) == []
    mismo = J.avisos([j1, j2], [("10.0.0.5", 26760), (" 10.0.0.5", 26760)])
    assert len(mismo) == 1 and "10.0.0.5" in str(mismo[0])
    j2.perfil["slot"] = 2                               # mismo teléfono, otro slot: válido
    j1.perfil["slot"] = 1
    assert J.avisos([j1, j2], [("10.0.0.5", 26760), ("10.0.0.5", 26760)]) == []
    j2.poner_perfil(_perfil(ds4=True, xbox=True), False)
    textos = [str(a) for a in J.avisos([j1, j2], [None, None])]
    assert len(textos) == 2                            # DS4+Xbox en J2, y tipos distintos


def test_solo_xbox_no_toca_el_original():
    p = _perfil(ds4=True, dsu=True)
    x = J.solo_xbox(p)
    assert x["salidas"]["xbox"] and not x["salidas"]["ds4"] and not x["salidas"]["dsu"]
    assert p["salidas"]["ds4"]


# ------------------------------------------------- dos dispositivos a la vez
def test_dos_motores_reciben_cada_uno_su_dispositivo():
    with SimuladorApp(semilla=1) as s1, SimuladorApp(semilla=2) as s2:
        base = 27811
        js = [J.Jugador(i, _perfil(dsu=True, dsu_puerto=base)) for i in range(2)]
        try:
            js[0].motor.conectar("127.0.0.1", s1.puerto, js[0].perfil)
            js[1].motor.conectar("127.0.0.1", s2.puerto, js[1].perfil)
            assert _esperar(lambda: all(j.motor.estado == CONECTADO for j in js))
            J.activar_en_orden([j.motor for j in js])
            fotos = [j.motor.foto() for j in js]
            assert all(f.salidas == ["Servidor DSU"] and not f.error_salida for f in fotos), \
                [f.error_salida for f in fotos]
            # cada servidor DSU en su puerto: el perfil + número de jugador
            assert [j.motor._servidor.puerto for j in js] == [base, base + 1]

            s1.presionar("F_IZQ")                     # J1: A
            s2.presionar("F_DER")                     # J2: Y
            s2.stick(1, 0)
            assert _esperar(lambda: js[0].motor.foto().logico.presionados() == ["A"]
                            and js[1].motor.foto().logico.presionados() == ["Y"], 2)
            assert abs(js[0].motor.foto().logico.lx) < 0.1 and js[1].motor.foto().logico.lx > 0.9
            s1.soltar()
            assert _esperar(lambda: js[0].motor.foto().logico.presionados() == [], 2)
            assert js[1].motor.foto().logico.presionados() == ["Y"]   # J2 no se entera

            # J1 pierde la señal: J2 sigue conectado
            s1.pausado = True
            time.sleep(1.0)
            assert js[0].motor.foto().estado != CONECTADO
            assert js[1].motor.foto().estado == CONECTADO and js[1].motor.foto().pps > 30
        finally:
            for j in js:
                j.motor.detener()


class _PadFalso:
    """Reemplaza al Xbox virtual: anota el orden en que se crean."""
    creados = []

    def __init__(self, vg=None, gyro_stick_cfg=None, indice=None):
        self.nombre = "Xbox 360"
        _PadFalso.creados.append(self)
        self.ultimo = None

    def actualizar(self, log):
        self.ultimo = log

    def neutral(self):
        pass

    def cerrar(self):
        pass


def test_activar_en_orden_jugador_1_siempre_primero(monkeypatch):
    monkeypatch.setattr(S, "SalidaXbox", _PadFalso)
    _PadFalso.creados = []
    with SimuladorApp(semilla=1) as s1, SimuladorApp(semilla=2) as s2:
        js = [J.Jugador(i, _perfil(xbox=True)) for i in range(2)]
        try:
            js[0].motor.conectar("127.0.0.1", s1.puerto, js[0].perfil)
            js[1].motor.conectar("127.0.0.1", s2.puerto, js[1].perfil)
            # El Jugador 2 se activó primero por su cuenta…
            js[1].motor.jugar(True)
            assert _esperar(lambda: len(_PadFalso.creados) == 1)
            # …«Activar los 2» los recrea en orden: J1 y luego J2
            _PadFalso.creados = []
            listos = J.activar_en_orden([j.motor for j in js])
            assert listos == [j.motor for j in js]
            assert [p for p in _PadFalso.creados] == [js[0].motor._salidas[0], js[1].motor._salidas[0]]
            s2.presionar("F_IZQ")
            assert _esperar(lambda: (js[1].motor._salidas[0].ultimo or 0)
                            and js[1].motor._salidas[0].ultimo.presionados() == ["A"], 2)
        finally:
            for j in js:
                j.motor.detener()


def test_activar_en_orden_no_se_cuelga_sin_conexion():
    m = J.Jugador(0, _perfil(xbox=True)).motor
    t0 = time.monotonic()
    assert J.activar_en_orden([m], timeout=0.5) == []
    assert m.jugando and time.monotonic() - t0 < 0.3        # sin hilo no espera


# ------------------------------------------- dos mandos Xbox reales (XInput)
class _Pad(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short),
                ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class _Estado(ctypes.Structure):
    # _reservado: XInputGetStateEx puede escribir 4 bytes más que XInputGetState
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", _Pad), ("_reservado", ctypes.c_uint)]


XI_A, XI_Y = 0x1000, 0x8000


@pytest.fixture(scope="module")
def xinput():
    if sys.platform != "win32":
        pytest.skip("XInput solo existe en Windows")
    ok, msg = S.estado_vigem()
    if not ok:
        pytest.skip("ViGEmBus no disponible: " + msg)
    dll = ctypes.windll.xinput1_4
    try:
        estado = dll[100]            # XInputGetStateEx (sin nombre): también reporta el botón Guía
    except (AttributeError, OSError):
        estado = dll.XInputGetState

    def leer():
        out = {}
        for i in range(4):
            e = _Estado()
            if estado(i, ctypes.byref(e)) == 0:
                out[i] = e.Gamepad
        return out
    return leer


def test_dos_mandos_xbox_reales_por_xinput(xinput):
    antes = set(xinput())
    if len(antes) > 2:
        pytest.skip(f"Ya hay {len(antes)} controles XInput conectados: no caben dos más")
    with SimuladorApp(semilla=1) as s1, SimuladorApp(semilla=2) as s2:
        js = [J.Jugador(i, _perfil(xbox=True)) for i in range(2)]
        try:
            js[0].motor.conectar("127.0.0.1", s1.puerto, js[0].perfil)
            js[1].motor.conectar("127.0.0.1", s2.puerto, js[1].perfil)
            assert _esperar(lambda: all(j.motor.estado == CONECTADO for j in js))
            js[0].motor.jugar(True)
            assert _esperar(lambda: len(set(xinput()) - antes) == 1), ("no apareció el Xbox del Jugador 1",
                                                                        js[0].motor.foto().salidas,
                                                                        js[0].motor.foto().error_salida, xinput())
            (idx1,) = set(xinput()) - antes
            js[1].motor.jugar(True)
            assert _esperar(lambda: len(set(xinput()) - antes) == 2), "no apareció el Xbox del Jugador 2"
            (idx2,) = set(xinput()) - antes - {idx1}
            assert idx1 < idx2, "el Jugador 1 debe ser el primer control XInput"
            assert [j.motor.foto().salidas for j in js] == [["Xbox 360"], ["Xbox 360"]]

            s1.presionar("F_IZQ")                     # J1 → A
            s2.presionar("F_DER")                     # J2 → Y
            s2.stick(0, 1)
            assert _esperar(lambda: xinput()[idx1].wButtons == XI_A and xinput()[idx2].wButtons == XI_Y, 2), \
                (hex(xinput()[idx1].wButtons), hex(xinput()[idx2].wButtons))
            assert abs(xinput()[idx1].sThumbLY) < 3000 and xinput()[idx2].sThumbLY > 29000
            s1.soltar()
            s2.soltar()
            s2.stick(0, 0)
            assert _esperar(lambda: xinput()[idx1].wButtons == 0 and xinput()[idx2].wButtons == 0, 2)

            # «Activar los 2» con todo ya activo: se recrean y el orden se mantiene
            J.activar_en_orden([j.motor for j in js])
            assert _esperar(lambda: len(set(xinput()) - antes) == 2)
            s2.presionar("F_IZQ")
            assert _esperar(lambda: xinput()[idx2].wButtons == XI_A and xinput()[idx1].wButtons == 0, 2)

            # Desactivar al Jugador 1 no se lleva al Jugador 2
            js[0].motor.jugar(False)
            assert _esperar(lambda: idx1 not in xinput() and idx2 in xinput(), 3)
        finally:
            for j in js:
                j.motor.detener()
    assert _esperar(lambda: set(xinput()) == antes, 3), "quedaron controles virtuales colgados"
