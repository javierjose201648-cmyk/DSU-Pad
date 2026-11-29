"""Modo «Xbox 360» de la app del teléfono: perfil, dibujo y salida al mando Xbox virtual.

Probado con el SIMULADOR (bits por posición, como el Classic), no con el teléfono real.
"""
import time

from app.core import controles as CT
from app.core import jugadores as J
from app.core import perfiles as PF
from app.core.motor import CONECTADO
from app.tests.robot import calibrar_con_robot
from app.tests.simulador import SimuladorApp
from app.tests.test_jugadores import _esperar, xinput  # noqa: F401

X = CT.XBOX_360

# botón del teléfono -> bit de XInput (XUSB_GAMEPAD_*)
XINPUT = {"X_A": 0x1000, "X_B": 0x2000, "X_X": 0x4000, "X_Y": 0x8000, "LB": 0x0100, "RB": 0x0200,
          "VISTA": 0x0020, "MENU": 0x0010, "VERDE": 0x0400, "D_ARRIBA": 0x0001, "D_ABAJO": 0x0002,
          "D_IZQ": 0x0004, "D_DER": 0x0008}


def test_perfil_por_defecto_xbox():
    p = PF.perfil_por_defecto(control="xbox-360")
    assert p["control"] == "xbox-360" and p["orientacion"] == "lado" and p["nombre"] == "Xbox 360"
    assert p["salidas"]["xbox"] and not p["salidas"]["ds4"] and not p["salidas"]["dsu"]
    # cada botón sale como lo que dice
    assert p["mapeo"] == {"A": "A", "B": "B", "X": "X", "Y": "Y", "L1": "L1", "R1": "R1", "L2": "L2",
                          "R2": "R2", "SELECT": "SELECT", "HOME": "HOME", "START": "START", "ARRIBA": "ARRIBA",
                          "DER": "DER", "ABAJO": "ABAJO", "IZQ": "IZQ"}
    bits = [b.esperado for b in X.botones]
    assert len(bits) == len(set(bits)) == 15
    assert set(X.sticks) == {"izq", "der"}
    # los demás controles siguen saliendo como DS4
    assert PF.perfil_por_defecto(control="wii-classic")["salidas"]["ds4"]


def test_dibujo_acostado_como_un_mando_xbox():
    """Con el teléfono acostado (arriba a la izquierda) cada cosa queda donde está en un mando Xbox."""
    def pos(x, y):                       # mismo giro que ControlWidget._p en "lado"
        return y / X.alto, 1 - x / X.ancho       # 0..1, (izquierda→derecha, arriba→abajo)

    def centro(fid):
        b = X.boton(fid)
        if b.forma == "rect":
            x, y, w, h = b.geo
            return pos(x + w / 2, y + h / 2)
        return pos(b.geo[0], b.geo[1])

    a, b, xx, y = (centro(f) for f in ("X_A", "X_B", "X_X", "X_Y"))
    assert a[1] > y[1] and b[0] > xx[0]                      # A abajo, Y arriba, B derecha, X izquierda
    assert abs(a[0] - y[0]) < 0.02 and abs(b[1] - xx[1]) < 0.02
    up, dn, iz, de = (centro(f) for f in ("D_ARRIBA", "D_ABAJO", "D_IZQ", "D_DER"))
    assert up[1] < dn[1] and iz[0] < de[0]
    for f in ("LB", "LT"):
        assert centro(f)[0] < 0.5 and centro(f)[1] < 0.4    # arriba a la izquierda
    for f in ("RB", "RT"):
        assert centro(f)[0] > 0.5 and centro(f)[1] < 0.4    # arriba a la derecha
    si, sd = pos(*X.sticks["izq"][:2]), pos(*X.sticks["der"][:2])
    assert si[0] < 0.5 and si[1] < 0.5 and sd[0] > 0.5 and sd[1] > 0.5
    assert si[0] < centro("D_ARRIBA")[0] + 0.1 and si[1] < centro("D_ARRIBA")[1]   # stick sobre la cruceta
    assert sd[0] < a[0] and sd[1] > a[1]                     # stick derecho abajo de A B X Y
    v, g, m = (centro(f) for f in ("VISTA", "VERDE", "MENU"))
    assert v[0] < g[0] < m[0]                                # Back · Guía · Start, de izquierda a derecha


def test_xbox_360_del_telefono_al_mando_xbox_por_xinput(xinput):  # noqa: F811
    antes = set(xinput())
    with SimuladorApp(control="xbox-360") as sim:
        _, perfil = calibrar_con_robot(sim, PF.perfil_por_defecto(control="xbox-360"))
        assert perfil["calibrado"] and perfil["salidas"]["xbox"]
        j = J.Jugador(0, perfil)
        try:
            j.motor.conectar("127.0.0.1", sim.puerto, perfil)
            assert _esperar(lambda: j.motor.estado == CONECTADO)
            j.motor.jugar(True)
            assert _esperar(lambda: len(set(xinput()) - antes) == 1), j.motor.foto().error_salida
            (i,) = set(xinput()) - antes
            assert j.motor.foto().salidas == ["Xbox 360"]

            for fid, bit in XINPUT.items():
                sim.soltar()
                sim.presionar(fid)
                assert _esperar(lambda: xinput()[i].wButtons == bit, 2), (fid, hex(xinput()[i].wButtons))
            sim.soltar()
            for fid, gatillo in (("LT", "bLeftTrigger"), ("RT", "bRightTrigger")):
                sim.presionar(fid)
                assert _esperar(lambda: getattr(xinput()[i], gatillo) > 200, 2), fid
                otro = "bRightTrigger" if gatillo == "bLeftTrigger" else "bLeftTrigger"
                assert getattr(xinput()[i], otro) == 0
                sim.soltar()
            assert _esperar(lambda: xinput()[i].wButtons == 0 and xinput()[i].bLeftTrigger == 0, 2)

            # sticks: «tu arriba» y «tu derecha» en cada uno
            sim.stick(0, 1)
            sim.stick(1, 0, "der")
            assert _esperar(lambda: xinput()[i].sThumbLY > 29000 and xinput()[i].sThumbRX > 29000, 2)
            g = xinput()[i]
            assert abs(g.sThumbLX) < 3000 and abs(g.sThumbRY) < 3000
            sim.stick(-1, 0)
            sim.stick(0, -1, "der")
            assert _esperar(lambda: xinput()[i].sThumbLX < -29000 and xinput()[i].sThumbRY < -29000, 2)
            sim.stick(0, 0)
            sim.stick(0, 0, "der")
            assert _esperar(lambda: abs(xinput()[i].sThumbLX) < 3000 and abs(xinput()[i].sThumbRY) < 3000, 2)
        finally:
            j.motor.detener()
    assert _esperar(lambda: set(xinput()) == antes, 3)
    time.sleep(0.2)
