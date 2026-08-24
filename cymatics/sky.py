# -*- coding: utf-8 -*-
"""
CA Sky - fond et eclairage cle du kit concept art.

Le shader decide comment la lumiere lit sur le volume, l'etage image decide
a quoi ressemble l'image. Il manquait ce qui vient avant les deux: d'ou vient
la lumiere, et ce qu'on voit derriere le sujet.

Ce module construit un monde complet dans un seul node tree nomme, avec:

    fond        degrade trois zones a horizon reglable, ou ciel physique
    soleil      disque et halo, orientes par elevation et azimut
    lune        disque avec phase, sa propre direction
    etoiles     semis par Voronoi, luminosite variable, voie lactee
    nuages      bande de bruit fractal a hauteur reglable
    lampe       un soleil Blender aligne sur le corps celeste choisi

C'est ce dernier point qui fait le lien avec le reste du kit. Le shader de
surface a besoin d'une key dominante pour montrer quoi que ce soit: un ciel
qui ne pose pas la lampe correspondante laisse le rendu plat et donne
l'impression que le shader ne fait rien.

Comme pour l'etage image, chaque reglage vit dans un noeud Value nomme:
bouger un curseur reecrit une valeur, il n'y a jamais de reconstruction.

Usage en script:

    from cymatics import sky
    sky.build_sky("night_moon")
    sky.set_sky("sun.intensity", 20.0)
    sky.sync_sun_lamp()
"""

import math

import bpy

from . import params as P
from .i18n import t
from .shader import MIX_A_C, MIX_B_C, MIX_FAC, MIX_OUT_C

# Sockets de la variante vectorielle du noeud Mix, absents de
# shader.py qui n'en a pas l'usage.
MIX_A_V, MIX_B_V = 4, 5
MIX_OUT_V = 1

SKY_NAME = "CYM_Sky"
SUN_OBJECT = "CYM_Sun"
GROUND_MATERIAL = "CYM_SkyGround"
DEG = math.pi / 180.0

# Axe de la voie lactee. Une valeur fixe suffit: on cherche une bande
# credible en travers du ciel, pas une carte du ciel reel.
MILKYWAY_AXIS = (0.36, 0.62, 0.70)


# ------------------------------------------------------------------ ambiances
# Un ciel ne porte que ce qui le decrit. Les cles absentes gardent la valeur
# courante, comme pour les ambiances de l'etage image.

SKIES = {
    "day_clear": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.10, 0.28, 0.62, 1.0),
        "base.horizon": (0.66, 0.76, 0.88, 1.0),
        "base.ground": (0.24, 0.20, 0.16, 1.0),
        "base.strength": 1.20,
        "base.haze": 0.25,
        "celestial.elevation": 0.95,
        "sun.enabled": True,
        "sun.color": (1.0, 0.96, 0.88, 1.0),
        "sun.intensity": 24.0,
        "sun.size": 1.2,
        "sun.glow": 0.20,
        "moon.enabled": False,
        "stars.enabled": False,
        "lamp.energy": 4.0,
        "lamp.follow_moon": False,
    },
    "golden_hour": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.18, 0.28, 0.52, 1.0),
        "base.horizon": (0.96, 0.62, 0.32, 1.0),
        "base.ground": (0.20, 0.14, 0.10, 1.0),
        "base.strength": 1.0,
        "base.haze": 0.65,
        "celestial.elevation": 0.09,
        "sun.enabled": True,
        "sun.color": (1.0, 0.72, 0.36, 1.0),
        "sun.intensity": 16.0,
        "sun.size": 3.0,
        "sun.glow": 0.55,
        "sun.glow_size": 24.0,
        "moon.enabled": False,
        "stars.enabled": False,
        "lamp.energy": 2.6,
        "lamp.follow_moon": False,
    },
    "blue_hour": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.05, 0.09, 0.26, 1.0),
        "base.horizon": (0.42, 0.40, 0.62, 1.0),
        "base.ground": (0.10, 0.10, 0.14, 1.0),
        "base.strength": 0.85,
        "base.haze": 0.45,
        "celestial.elevation": -0.10,
        "sun.enabled": True,
        "sun.color": (1.0, 0.54, 0.34, 1.0),
        "sun.intensity": 6.0,
        "sun.size": 4.0,
        "sun.glow": 0.60,
        "sun.glow_size": 16.0,
        "stars.enabled": True,
        "stars.intensity": 1.2,
        "stars.horizon_fade": 0.55,
        "lamp.energy": 1.2,
        "lamp.follow_moon": False,
    },
    "night_moon": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.010, 0.020, 0.055, 1.0),
        "base.horizon": (0.055, 0.085, 0.155, 1.0),
        "base.ground": (0.020, 0.024, 0.036, 1.0),
        "base.strength": 0.85,
        "base.haze": 0.30,
        "celestial.elevation": -0.35,
        "sun.enabled": False,
        "moon.enabled": True,
        "moon.elevation": 0.72,
        "moon.azimuth": -1.10,
        "moon.size": 3.2,
        "moon.intensity": 8.0,
        "moon.phase": 0.30,
        "moon.glow": 0.40,
        "stars.enabled": True,
        "stars.intensity": 4.0,
        "stars.density": 300.0,
        "stars.milkyway": 0.25,
        "lamp.energy": 1.1,
        "lamp.follow_moon": True,
    },
    "starfield": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.004, 0.008, 0.022, 1.0),
        "base.horizon": (0.020, 0.030, 0.060, 1.0),
        "base.ground": (0.008, 0.010, 0.016, 1.0),
        "base.strength": 1.0,
        "base.haze": 0.10,
        "sun.enabled": False,
        "moon.enabled": False,
        "stars.enabled": True,
        "stars.density": 420.0,
        "stars.intensity": 7.0,
        "stars.size": 0.26,
        "stars.horizon_fade": 0.25,
        "stars.milkyway": 0.75,
        "lamp.energy": 0.5,
        "lamp.follow_moon": False,
    },
    "overcast": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.42, 0.45, 0.50, 1.0),
        "base.horizon": (0.60, 0.62, 0.64, 1.0),
        "base.ground": (0.22, 0.22, 0.22, 1.0),
        "base.strength": 1.1,
        "base.haze": 0.15,
        "celestial.elevation": 0.75,
        "sun.enabled": False,
        "moon.enabled": False,
        "stars.enabled": False,
        "clouds.enabled": True,
        "clouds.amount": 0.85,
        "clouds.scale": 2.2,
        "clouds.color": (0.72, 0.73, 0.76, 1.0),
        "clouds.height": -0.10,
        "clouds.softness": 0.60,
        "lamp.energy": 1.6,
        "lamp.follow_moon": False,
    },
    "alien_dusk": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.16, 0.06, 0.30, 1.0),
        "base.horizon": (0.72, 0.30, 0.46, 1.0),
        "base.ground": (0.14, 0.10, 0.16, 1.0),
        "base.strength": 1.0,
        "base.haze": 0.55,
        "celestial.elevation": 0.06,
        "sun.enabled": True,
        "sun.color": (0.86, 1.0, 0.62, 1.0),
        "sun.intensity": 14.0,
        "sun.size": 6.0,
        "sun.glow": 0.50,
        "moon.enabled": True,
        "moon.elevation": 0.50,
        "moon.azimuth": 1.90,
        "moon.size": 8.0,
        "moon.color": (1.0, 0.72, 0.86, 1.0),
        "moon.intensity": 2.5,
        "moon.phase": -0.20,
        "stars.enabled": True,
        "stars.intensity": 2.0,
        "stars.milkyway": 0.35,
        "lamp.energy": 2.2,
        "lamp.follow_moon": False,
    },
    # Ciels de moteur: degrade franc, horizon clair et brume large, c'est
    # ce qui referme le decor et sature la ligne d'horizon.
    "wow_day": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.13, 0.38, 0.76, 1.0),
        "base.horizon": (0.66, 0.82, 0.92, 1.0),
        "base.ground": (0.26, 0.28, 0.22, 1.0),
        "base.strength": 1.15,
        "base.haze": 0.45,
        "base.horizon_blur": 0.55,
        "celestial.elevation": 0.62,
        "celestial.azimuth": 0.90,
        "sun.enabled": True,
        "sun.color": (1.0, 0.94, 0.80, 1.0),
        "sun.intensity": 18.0,
        "sun.size": 2.4,
        "sun.glow": 0.30,
        "sun.glow_size": 30.0,
        "moon.enabled": False,
        "stars.enabled": False,
        "clouds.enabled": True,
        "clouds.amount": 0.32,
        "clouds.scale": 2.4,
        "clouds.color": (0.96, 0.96, 0.94, 1.0),
        "clouds.height": 0.18,
        "lamp.energy": 3.2,
        "lamp.follow_moon": False,
    },
    "wow_night": {
        "base.mode": "GRADIENT",
        "base.zenith": (0.020, 0.045, 0.14, 1.0),
        "base.horizon": (0.10, 0.17, 0.34, 1.0),
        "base.ground": (0.035, 0.045, 0.075, 1.0),
        "base.strength": 0.95,
        "base.haze": 0.40,
        "base.horizon_blur": 0.55,
        "sun.enabled": False,
        "moon.enabled": True,
        "moon.elevation": 0.68,
        "moon.azimuth": -0.90,
        "moon.size": 4.5,
        "moon.color": (0.80, 0.88, 1.0, 1.0),
        "moon.intensity": 9.0,
        "moon.phase": 0.0,
        "moon.glow": 0.45,
        "stars.enabled": True,
        "stars.intensity": 3.2,
        "stars.density": 280.0,
        "stars.milkyway": 0.20,
        "clouds.enabled": True,
        "clouds.amount": 0.25,
        "clouds.color": (0.30, 0.38, 0.56, 1.0),
        "lamp.energy": 1.4,
        "lamp.follow_moon": True,
    },
}

SKY_KEYS = tuple(SKIES)


# -------------------------------------------------------------- helpers

def tree():
    """Le groupe de ciel. Une seule instance, partagee par tout ce qui le lit."""
    return bpy.data.node_groups.get(SKY_NAME)


def _uses_group(node_tree):
    if node_tree is None:
        return False
    return any(n.type == "GROUP" and n.node_tree is not None
               and n.node_tree.name == SKY_NAME for n in node_tree.nodes)


def world():
    """Le monde qui lit le groupe de ciel, ou None."""
    for w in bpy.data.worlds:
        if _uses_group(w.node_tree):
            return w
    return None


def ground_materials():
    """Materiaux qui projettent le ciel sur de la geometrie."""
    return [m for m in bpy.data.materials
            if m.use_nodes and m.name.startswith(GROUND_MATERIAL)
            and _uses_group(m.node_tree)]


def _new(nt, idname, x=0, y=0, name=None, label=""):
    try:
        node = nt.nodes.new(idname)
    except (RuntimeError, TypeError):
        return None
    node.location = (x, y)
    if name:
        node.name = name
    if label:
        node.label = label
    return node


def _out(node, name=None, index=0):
    if node is None:
        return None
    if name is not None and name in node.outputs:
        return node.outputs[name]
    try:
        return node.outputs[index]
    except IndexError:
        return None


class _Sky:
    """Fabrique de noeuds sur le node tree du monde."""

    def __init__(self, nt):
        self.nt = nt
        self.ctl = {}

    def value(self, ident, v, x, y, label=""):
        n = _new(self.nt, "ShaderNodeValue", x, y, ident, label or ident)
        if n is None:
            return None
        n.width = 190
        n.outputs[0].default_value = float(v)
        self.ctl[ident] = n.outputs[0]
        return n

    def color(self, ident, rgba, x, y, label=""):
        """Une couleur vit sur un noeud RGB, contrairement au compositeur."""
        n = _new(self.nt, "ShaderNodeRGB", x, y, ident, label or ident)
        if n is None:
            return None
        n.outputs[0].default_value = tuple(rgba)
        self.ctl[ident] = n.outputs[0]
        return n

    def v(self, ident):
        return self.ctl.get(ident)

    def math(self, op, a=None, b=None, x=0, y=0, name=None, label=""):
        n = _new(self.nt, "ShaderNodeMath", x, y, name, label)
        if n is None:
            return None
        n.operation = op
        if a is not None:
            n.inputs[0].default_value = a
        if b is not None:
            n.inputs[1].default_value = b
        return n

    def vmath(self, op, x=0, y=0, name=None, label=""):
        n = _new(self.nt, "ShaderNodeVectorMath", x, y, name, label)
        if n is not None:
            n.operation = op
        return n

    def mix(self, blend="MIX", fac=0.5, x=0, y=0, name=None, label=""):
        n = _new(self.nt, "ShaderNodeMix", x, y, name, label)
        if n is None:
            return None
        n.data_type = "RGBA"
        n.blend_type = blend
        n.clamp_factor = True
        n.inputs[MIX_FAC].default_value = fac
        return n

    def mr(self, fmin=0.0, fmax=1.0, tmin=0.0, tmax=1.0, interp="SMOOTHSTEP",
           x=0, y=0, name=None, label=""):
        n = _new(self.nt, "ShaderNodeMapRange", x, y, name, label)
        if n is None:
            return None
        n.interpolation_type = interp
        n.clamp = True
        n.inputs[1].default_value = fmin
        n.inputs[2].default_value = fmax
        n.inputs[3].default_value = tmin
        n.inputs[4].default_value = tmax
        return n

    def link(self, from_socket, to_node, to_name):
        if from_socket is None or to_node is None:
            return False
        sock = to_node.inputs.get(to_name)
        if sock is None:
            return False
        try:
            self.nt.links.new(from_socket, sock)
            return True
        except (RuntimeError, TypeError):
            return False

    def li(self, from_socket, to_node, index):
        if from_socket is None or to_node is None:
            return False
        try:
            self.nt.links.new(from_socket, to_node.inputs[index])
            return True
        except (IndexError, RuntimeError, TypeError):
            return False

    def direction(self, elev_ident, azim_ident, x, y, name):
        """Vecteur unitaire depuis une elevation et un azimut.

        dir = (cos e cos a, cos e sin a, sin e). Ecrit en noeuds plutot que
        calcule en Python: la direction doit suivre le curseur sans passer
        par une reconstruction, et c'est elle qui porte toute la mise en
        place de la lumiere.
        """
        ce = self.math("COSINE", x=x, y=y, label="cos elev")
        se = self.math("SINE", x=x, y=y - 160, label="sin elev")
        ca = self.math("COSINE", x=x, y=y - 320, label="cos azim")
        sa = self.math("SINE", x=x, y=y - 480, label="sin azim")
        for node in (ce, se):
            self.li(self.v(elev_ident), node, 0)
        for node in (ca, sa):
            self.li(self.v(azim_ident), node, 0)

        vx = self.math("MULTIPLY", x=x + 180, y=y)
        self.li(_out(ce), vx, 0)
        self.li(_out(ca), vx, 1)
        vy = self.math("MULTIPLY", x=x + 180, y=y - 200)
        self.li(_out(ce), vy, 0)
        self.li(_out(sa), vy, 1)

        comb = _new(self.nt, "ShaderNodeCombineXYZ", x + 360, y, name)
        self.li(_out(vx), comb, 0)
        self.li(_out(vy), comb, 1)
        self.li(_out(se), comb, 2)
        return _out(comb)

    def disc(self, view, direction, size_ident, x, y, prefix):
        """Masque d'un disque celeste et sa proximite angulaire.

        Renvoie (masque du disque, proximite). La proximite sert au halo:
        elle vaut 1 au centre et decroit sur tout le ciel, la ou le masque
        s'arrete au bord du disque.
        """
        dot = self.vmath("DOT_PRODUCT", x, y, prefix + "Dot")
        self.li(view, dot, 0)
        self.li(direction, dot, 1)
        prox = _out(dot, "Value", 1)

        rad = self.math("MULTIPLY", b=DEG, x=x + 180, y=y - 200,
                        label="degres")
        self.li(self.v(size_ident), rad, 0)
        cos_in = self.math("COSINE", x=x + 360, y=y - 200)
        self.li(_out(rad), cos_in, 0)
        # Bord exterieur: un disque parfaitement net accroche l'oeil comme
        # un defaut de rendu, quelques dixiemes de degre suffisent.
        wide = self.math("MULTIPLY", b=1.06, x=x + 360, y=y - 360)
        self.li(_out(rad), wide, 0)
        cos_out = self.math("COSINE", x=x + 540, y=y - 360)
        self.li(_out(wide), cos_out, 0)

        mask = self.mr(0.0, 1.0, 0.0, 1.0, "SMOOTHSTEP", x + 720, y,
                       prefix + "Mask")
        self.li(prox, mask, 0)
        self.li(_out(cos_out), mask, 1)
        self.li(_out(cos_in), mask, 2)
        return _out(mask), prox


# ----------------------------------------------------------- construction

def _resolve(preset, values):
    merged = P.sky_defaults()
    if preset:
        merged.update(SKIES.get(preset, {}))
    if values:
        merged.update({k: v for k, v in values.items() if k in merged})
    return merged


def build_sky(preset=None, values=None, assign=True, name="CYM_World"):
    """Construit le ciel et le pose sur la scene.

    Le ciel vit dans un node group et non dans le monde. C'est ce qui permet
    de le lire ailleurs: un sol qui echantillonne le meme groupe montre
    exactement la meme chose que le fond, donc l'horizon se referme au lieu
    de laisser une couture entre le sol et le ciel.

    Toutes les couches sont construites meme eteintes, exactement comme les
    etages de l'image: un interrupteur est un facteur, pas une
    reconstruction.
    """
    merged = _resolve(preset, values)
    ng = _build_group(merged)
    w = _build_world(ng, name, assign)
    if ng.get("cym_interface_rebuilt"):
        # L'interface a change: les instances ont perdu leurs sockets, il
        # faut refaire les materiaux qui lisaient le groupe.
        for mat in ground_materials():
            build_ground_material(merged, name=mat.name)
    refresh_projections(merged)
    sync_sun_lamp(merged)
    return w


# Interface du groupe. Elle ne bouge jamais, et c'est voulu: voir
# _ensure_interface.
SKY_INTERFACE = (("Vector", "INPUT", "NodeSocketVector"),
                 ("Color", "OUTPUT", "NodeSocketColor"),
                 ("Strength", "OUTPUT", "NodeSocketFloat"))


def _ensure_interface(ng):
    """Cree l'interface du groupe, mais seulement si elle differe.

    interface.clear() detruit les sockets de toutes les instances posees.
    Le monde est reconstruit juste apres et ne s'en apercoit pas, mais un
    materiau de projection, lui, perd ses branchements: son emission
    retombe sur du blanc, et le sol vire au blanc pur a la reconstruction
    suivante. Tant que l'interface est deja la bonne, on n'y touche pas.
    """
    current = {(i.name, i.in_out, i.bl_socket_idname)
               for i in ng.interface.items_tree
               if getattr(i, "item_type", "SOCKET") == "SOCKET"}
    if current == set(SKY_INTERFACE):
        return False
    ng.interface.clear()
    for name, in_out, socket_type in SKY_INTERFACE:
        ng.interface.new_socket(name, in_out=in_out, socket_type=socket_type)
    return True


def _build_group(values):
    """Le groupe lui meme. Une direction entre, une couleur sort."""
    ng = bpy.data.node_groups.get(SKY_NAME)
    if ng is None:
        ng = bpy.data.node_groups.new(SKY_NAME, "ShaderNodeTree")
    ng.nodes.clear()
    rebuilt = _ensure_interface(ng)
    ng["cym_interface_rebuilt"] = rebuilt

    g = _Sky(ng)
    _build_sky_controls(g, values)

    gi = _new(ng, "NodeGroupInput", -2600, 0, "CYM_Sky_Input")
    go = _new(ng, "NodeGroupOutput", 2600, 0, "CYM_Sky_Output")

    view = g.vmath("NORMALIZE", -2400, 0, "CYM_Sky_View")
    g.li(_out(gi), view, 0)
    view_socket = _out(view, "Vector")

    sep = _new(ng, "ShaderNodeSeparateXYZ", -2200, -200, "CYM_Sky_Axis")
    g.li(view_socket, sep, 0)
    height = _out(sep, "Z", 2)

    # Les deux directions sont posees avant les couches: la brume du fond
    # en depend deja, et elles servent ensuite aux disques.
    g.ctl["__sun_dir"] = g.direction("CYM_Sky_Elev", "CYM_Sky_Azim",
                                     -2200, 1200, "CYM_Sky_SunDir")
    g.ctl["__moon_dir"] = g.direction("CYM_Sky_MoonElev", "CYM_Sky_MoonAzim",
                                      -2200, 400, "CYM_Sky_MoonDir")

    col = _build_base(g, values, height, view_socket)
    col = _build_clouds(g, col, height, view_socket)
    col = _build_stars(g, col, height, view_socket)
    col = _build_celestial(g, col, view_socket, height)

    g.li(col, go, 0)
    g.li(g.v("CYM_Sky_Strength"), go, 1)
    _apply_sky_direct(ng, values)
    return ng


def _build_world(ng, name, assign):
    """Le monde ne fait plus que fournir la direction du regard."""
    w = world()
    if w is None:
        w = bpy.data.worlds.get(name) or bpy.data.worlds.new(name)
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()

    out = _new(nt, "ShaderNodeOutputWorld", 600, 0, "CYM_Sky_WorldOut")
    bg = _new(nt, "ShaderNodeBackground", 400, 0, "CYM_Sky_Background")
    grp = _new(nt, "ShaderNodeGroup", 140, 0, "CYM_Sky_Group")
    if grp is None:
        return w
    grp.node_tree = ng
    grp.width = 240
    coord = _new(nt, "ShaderNodeTexCoord", -200, 0, "CYM_Sky_Coord")

    links = nt.links
    try:
        links.new(coord.outputs["Generated"], grp.inputs[0])
        links.new(grp.outputs["Color"], bg.inputs["Color"])
        links.new(grp.outputs["Strength"], bg.inputs["Strength"])
        links.new(bg.outputs["Background"], out.inputs["Surface"])
    except (KeyError, RuntimeError, TypeError):
        pass

    if assign:
        bpy.context.scene.world = w
    return w


def _build_sky_controls(g, values):
    """Un noeud par reglage, range en cadres par section.

    Le choix du fond n'est pas un flottant mais il pilote un melange, donc
    il lui faut quand meme un noeud Value: c'est lui qui rend la bascule
    immediate au lieu de demander une reconstruction.
    """
    g.value("CYM_Sky_Mode",
            1.0 if values.get("base.mode") == "PHYSICAL" else 0.0,
            -3400, 1750, t("prop.base.mode"))
    x0, y0 = -3400, 1600
    for i, section in enumerate(P.SKY_SECTIONS):
        # Les reglages de lampe n'ont pas de noeud: ils vivent sur un objet.
        params = [p for p in P.sky_params(section.key)
                  if p.kind in ("v", "b", "c") and p.ident]
        if not params:
            continue
        frame = _new(g.nt, "NodeFrame", 0, 0, name="CYM_SkyFrame_" + section.key)
        if frame is not None:
            frame.label = t("sky." + section.key)
            frame.label_size = 22
            frame.shrink = True
        col_x = x0 + (i % 4) * 240
        col_y = y0 - (i // 4) * 1200
        for row, p in enumerate(params):
            value = values.get(p.path, p.default)
            if p.kind == "c":
                node = g.color(p.ident, value, col_x, col_y - row * 105,
                               t(p.key))
            else:
                node = g.value(p.ident, 1.0 if value is True else
                               (0.0 if value is False else float(value)),
                               col_x, col_y - row * 105, t(p.key))
            if node is not None and frame is not None:
                node.parent = frame


def _build_base(g, values, height, view):
    """Degrade trois zones, ou ciel physique, plus la brume d'horizon."""
    # Position relative a l'horizon, ce qui permet de le monter ou de le
    # descendre sans toucher aux couleurs.
    rel = g.math("SUBTRACT", x=-2000, y=200, label="hauteur relative")
    g.li(height, rel, 0)
    g.li(g.v("CYM_Sky_HorizonH"), rel, 1)

    up = g.mr(0.0, 1.0, 0.0, 1.0, "SMOOTHSTEP", -1800, 200, "CYM_Sky_Up")
    g.li(_out(rel), up, 0)
    g.li(g.v("CYM_Sky_HorizonB"), up, 2)

    neg = g.math("MULTIPLY", b=-1.0, x=-1800, y=0)
    g.li(g.v("CYM_Sky_HorizonB"), neg, 0)
    down = g.mr(0.0, 1.0, 1.0, 0.0, "SMOOTHSTEP", -1600, 0, "CYM_Sky_Down")
    g.li(_out(rel), down, 0)
    g.li(_out(neg), down, 1)
    down.inputs[2].default_value = 0.0

    sky = g.mix("MIX", 0.0, -1400, 200, "CYM_Sky_Gradient", t("sky.base"))
    g.li(_out(up), sky, MIX_FAC)
    g.li(g.v("CYM_Sky_Horizon"), sky, MIX_A_C)
    g.li(g.v("CYM_Sky_Zenith"), sky, MIX_B_C)

    grounded = g.mix("MIX", 0.0, -1200, 200, "CYM_Sky_Ground_Mix")
    g.li(_out(down), grounded, MIX_FAC)
    g.li(_out(sky, index=MIX_OUT_C), grounded, MIX_A_C)
    g.li(g.v("CYM_Sky_Ground"), grounded, MIX_B_C)
    col = _out(grounded, index=MIX_OUT_C)

    # Ciel physique en variante, melange par un simple facteur: les deux
    # existent dans le graphe, basculer ne reconstruit rien.
    physical = _new(g.nt, "ShaderNodeTexSky", -1400, -600, "CYM_Sky_Physical")
    if physical is not None:
        try:
            physical.sky_type = "NISHITA"
        except (TypeError, ValueError):
            pass
        mode = g.mix("MIX", 0.0, -1000, 200, "CYM_Sky_ModeNode",
                     t("prop.base.mode"))
        g.li(g.v("CYM_Sky_Mode"), mode, MIX_FAC)
        g.li(col, mode, MIX_A_C)
        g.li(_out(physical, "Color"), mode, MIX_B_C)
        col = _out(mode, index=MIX_OUT_C)

    # Brume: la lumiere du corps celeste deborde sur l'horizon. C'est elle
    # qui donne l'heure, plus que la couleur du zenith.
    #
    # Elle suit le corps reellement allume. Rester accrochee au soleil
    # donnait un voile chaud en pleine nuit, alors meme que le disque etait
    # eteint: la scene se croyait au crepuscule.
    dir_h = _new(g.nt, "ShaderNodeMix", -1900, 1100, "CYM_Sky_HazeDir")
    dir_h.data_type = "VECTOR"
    dir_h.clamp_factor = True
    g.li(g.v("CYM_Sky_SunOn"), dir_h, MIX_FAC)
    g.li(g.ctl.get("__moon_dir"), dir_h, MIX_A_V)
    g.li(g.ctl.get("__sun_dir"), dir_h, MIX_B_V)

    col_h = g.mix("MIX", 0.0, -1900, 700, "CYM_Sky_HazeColor", t("sky.haze"))
    g.li(g.v("CYM_Sky_SunOn"), col_h, MIX_FAC)
    g.li(g.v("CYM_Sky_MoonColor"), col_h, MIX_A_C)
    g.li(g.v("CYM_Sky_SunColor"), col_h, MIX_B_C)

    lit = g.math("MAXIMUM", x=-1900, y=520, label=t("graph.gate"))
    g.li(g.v("CYM_Sky_SunOn"), lit, 0)
    g.li(g.v("CYM_Sky_MoonOn"), lit, 1)

    dot = g.vmath("DOT_PRODUCT", -1700, 900, "CYM_Sky_HazeDot")
    g.li(view, dot, 0)
    g.li(_out(dir_h, index=MIX_OUT_V), dot, 1)
    near = g.mr(0.2, 1.0, 0.0, 1.0, "SMOOTHSTEP", -1500, 900)
    g.li(_out(dot, "Value", 1), near, 0)

    band = g.math("ABSOLUTE", x=-1500, y=700)
    g.li(_out(rel), band, 0)
    band_m = g.mr(0.0, 0.55, 1.0, 0.0, "SMOOTHSTEP", -1300, 700)
    g.li(_out(band), band_m, 0)

    hz = g.math("MULTIPLY", x=-1150, y=900, label=t("sky.haze"))
    g.li(_out(near), hz, 0)
    g.li(_out(band_m), hz, 1)
    hz2 = g.math("MULTIPLY", x=-1000, y=900)
    g.li(_out(hz), hz2, 0)
    g.li(g.v("CYM_Sky_Haze"), hz2, 1)
    hz3 = g.math("MULTIPLY", x=-900, y=700)
    g.li(_out(hz2), hz3, 0)
    g.li(_out(lit), hz3, 1)

    hazed = g.mix("MIX", 0.0, -800, 200, "CYM_Sky_HazeMix", t("sky.haze"))
    g.li(_out(hz3), hazed, MIX_FAC)
    g.li(col, hazed, MIX_A_C)
    g.li(_out(col_h, index=MIX_OUT_C), hazed, MIX_B_C)
    return _out(hazed, index=MIX_OUT_C)


def _build_clouds(g, col, height, view):
    """Bande de bruit fractal, posee a une hauteur reglable."""
    noise = _new(g.nt, "ShaderNodeTexNoise", -800, -900, "CYM_Sky_CloudsNoise")
    if noise is None:
        return col
    g.li(view, noise, 0)
    g.link(g.v("CYM_Sky_CloudsScale"), noise, "Scale")
    g.link(g.v("CYM_Sky_CloudsDetail"), noise, "Detail")

    # Couverture: le seuil descend quand la quantite monte.
    inv = g.math("SUBTRACT", a=1.0, x=-600, y=-1100, label=t("sky.coverage"))
    g.li(g.v("CYM_Sky_CloudsAmt"), inv, 1)
    top = g.math("ADD", x=-420, y=-1100)
    g.li(_out(inv), top, 0)
    g.li(g.v("CYM_Sky_CloudsSoft"), top, 1)

    cover = g.mr(0.5, 0.8, 0.0, 1.0, "SMOOTHSTEP", -240, -900,
                 "CYM_Sky_CloudsCover")
    g.li(_out(noise, "Fac", 0), cover, 0)
    g.li(_out(inv), cover, 1)
    g.li(_out(top), cover, 2)

    # Confinement en hauteur: sans cela les nuages tapissent aussi le sol.
    rel = g.math("SUBTRACT", x=-600, y=-1300)
    g.li(height, rel, 0)
    g.li(g.v("CYM_Sky_CloudsHeight"), rel, 1)
    band = g.mr(0.0, 0.35, 0.0, 1.0, "SMOOTHSTEP", -420, -1300,
                "CYM_Sky_CloudsBand")
    g.li(_out(rel), band, 0)

    fac = g.math("MULTIPLY", x=-60, y=-900)
    g.li(_out(cover), fac, 0)
    g.li(_out(band), fac, 1)
    gate = g.math("MULTIPLY", x=120, y=-900, label=t("graph.gate"))
    g.li(_out(fac), gate, 0)
    g.li(g.v("CYM_Sky_CloudsOn"), gate, 1)

    mixn = g.mix("MIX", 0.0, 300, 200, "CYM_Sky_CloudsMix", t("sky.clouds"))
    g.li(_out(gate), mixn, MIX_FAC)
    g.li(col, mixn, MIX_A_C)
    g.li(g.v("CYM_Sky_CloudsColor"), mixn, MIX_B_C)
    return _out(mixn, index=MIX_OUT_C)


def _build_stars(g, col, height, view):
    """Semis d'etoiles par Voronoi, plus la bande de voie lactee.

    Le Voronoi place un point par cellule, ce qui donne un semis regulier
    sans amas ni trous. La luminosite est tiree de la couleur de cellule
    portee au cube: beaucoup d'etoiles faibles, quelques unes franches,
    ce qui est la seule chose qui distingue un ciel d'un bruit blanc.
    """
    vor = _new(g.nt, "ShaderNodeTexVoronoi", -800, -1900, "CYM_Sky_Stars")
    if vor is None:
        return col
    try:
        vor.feature = "F1"
        vor.voronoi_dimensions = "3D"
    except (TypeError, ValueError):
        pass
    g.li(view, vor, 0)
    g.link(g.v("CYM_Sky_StarsDens"), vor, "Scale")

    radius = g.math("MULTIPLY", b=0.22, x=-600, y=-2100, label=t("sky.size"))
    g.li(g.v("CYM_Sky_StarsSize"), radius, 0)
    dot = g.mr(0.0, 0.2, 1.0, 0.0, "SMOOTHSTEP", -420, -1900,
               "CYM_Sky_StarsDot")
    g.li(_out(vor, "Distance", 0), dot, 0)
    g.li(_out(radius), dot, 2)
    dot.inputs[1].default_value = 0.0

    bw = _new(g.nt, "ShaderNodeRGBToBW", -600, -2300, "CYM_Sky_StarsRandom")
    g.li(_out(vor, "Color", 1), bw, 0)
    bright = g.math("POWER", b=3.0, x=-420, y=-2300, label=t("sky.brightness"))
    g.li(_out(bw), bright, 0)

    # Les etoiles s'eteignent pres de l'horizon, ou l'atmosphere les mange.
    fade = g.mr(0.0, 0.4, 0.0, 1.0, "SMOOTHSTEP", -420, -2500,
                "CYM_Sky_StarsFadeMask")
    g.li(height, fade, 0)
    g.li(g.v("CYM_Sky_StarsFade"), fade, 2)

    amt = g.math("MULTIPLY", x=-240, y=-1900)
    g.li(_out(dot), amt, 0)
    g.li(_out(bright), amt, 1)
    amt2 = g.math("MULTIPLY", x=-60, y=-1900)
    g.li(_out(amt), amt2, 0)
    g.li(_out(fade), amt2, 1)

    # Voie lactee: une bande de bruit en travers du ciel, alignee sur un axe
    # fixe. Elle porte aussi un semis plus dense, d'ou l'addition avant le
    # dosage final.
    axis = _new(g.nt, "ShaderNodeCombineXYZ", -800, -2700, "CYM_Sky_MwAxis")
    for i, v in enumerate(MILKYWAY_AXIS):
        axis.inputs[i].default_value = v
    mw_dot = g.vmath("DOT_PRODUCT", -600, -2700, "CYM_Sky_MwDot")
    g.li(view, mw_dot, 0)
    g.li(_out(axis), mw_dot, 1)
    mw_abs = g.math("ABSOLUTE", x=-420, y=-2700)
    g.li(_out(mw_dot, "Value", 1), mw_abs, 0)
    mw_band = g.mr(0.0, 0.34, 1.0, 0.0, "SMOOTHSTEP", -240, -2700,
                   "CYM_Sky_MwBand")
    g.li(_out(mw_abs), mw_band, 0)
    mw_noise = _new(g.nt, "ShaderNodeTexNoise", -600, -2900, "CYM_Sky_MwNoise")
    if mw_noise is not None:
        g.li(view, mw_noise, 0)
        mw_noise.inputs["Scale"].default_value = 3.5
        mw_noise.inputs["Detail"].default_value = 8.0
        mw_noise.inputs["Roughness"].default_value = 0.62
    mw = g.math("MULTIPLY", x=-60, y=-2700)
    g.li(_out(mw_band), mw, 0)
    g.li(_out(mw_noise, "Fac", 0), mw, 1)
    mw2 = g.math("MULTIPLY", x=120, y=-2700)
    g.li(_out(mw), mw2, 0)
    g.li(g.v("CYM_Sky_MilkyWay"), mw2, 1)
    mw3 = g.math("MULTIPLY", b=0.35, x=300, y=-2700)
    g.li(_out(mw2), mw3, 0)
    mw4 = g.math("MULTIPLY", x=480, y=-2700, label=t("sky.horizon_fade"))
    g.li(_out(mw3), mw4, 0)
    g.li(_out(fade), mw4, 1)

    total = g.math("ADD", x=120, y=-1900)
    g.li(_out(amt2), total, 0)
    g.li(_out(mw4), total, 1)
    lit = g.math("MULTIPLY", x=300, y=-1900)
    g.li(_out(total), lit, 0)
    g.li(g.v("CYM_Sky_StarsInt"), lit, 1)
    gate = g.math("MULTIPLY", x=480, y=-1900, label=t("graph.gate"))
    g.li(_out(lit), gate, 0)
    g.li(g.v("CYM_Sky_StarsOn"), gate, 1)

    tinted = g.mix("MULTIPLY", 1.0, 660, -1900, "CYM_Sky_StarsTint")
    g.li(g.v("CYM_Sky_StarsColor"), tinted, MIX_A_C)
    g.li(_out(gate), tinted, MIX_B_C)

    added = g.mix("ADD", 1.0, 860, 200, "CYM_Sky_StarsMix", t("sky.stars"))
    g.li(col, added, MIX_A_C)
    g.li(_out(tinted, index=MIX_OUT_C), added, MIX_B_C)
    return _out(added, index=MIX_OUT_C)


def _build_celestial(g, col, view, height):
    """Disques et halos du soleil et de la lune."""
    col = _build_body(g, col, view, g.ctl.get("__sun_dir"), "sun", 1200)
    col = _build_body(g, col, view, g.ctl.get("__moon_dir"), "moon", 1800,
                      phase_ident="CYM_Sky_MoonPhase")
    return col


_BODY_IDENTS = {
    "sun": ("CYM_Sky_SunOn", "CYM_Sky_SunSize", "CYM_Sky_SunColor",
            "CYM_Sky_SunInt", "CYM_Sky_SunGlow", "CYM_Sky_SunGlowSize"),
    "moon": ("CYM_Sky_MoonOn", "CYM_Sky_MoonSize", "CYM_Sky_MoonColor",
             "CYM_Sky_MoonInt", "CYM_Sky_MoonGlow", "CYM_Sky_SunGlowSize"),
}


def _build_body(g, col, view, direction, key, x, phase_ident=None):
    on, size, color, intensity, glow, glow_size = _BODY_IDENTS[key]
    prefix = "CYM_Sky_" + key.title()
    mask, prox = g.disc(view, direction, size, x - 2600, -3400, prefix)
    if mask is None:
        return col

    if phase_ident is not None:
        mask = _apply_phase(g, mask, view, direction, phase_ident, x - 1400)

    disc = g.math("MULTIPLY", x=x - 1200, y=-3400)
    g.li(mask, disc, 0)
    g.li(g.v(intensity), disc, 1)

    # Halo: la proximite angulaire portee a une puissance elevee donne une
    # decroissance rapide, seule fidele a ce qu'on voit autour d'une source.
    pos = g.math("MAXIMUM", b=0.0, x=x - 1200, y=-3600)
    g.li(prox, pos, 0)
    fall = g.math("POWER", x=x - 1020, y=-3600, label=t("sky.glow"))
    g.li(_out(pos), fall, 0)
    g.li(g.v(glow_size), fall, 1)
    halo = g.math("MULTIPLY", x=x - 840, y=-3600)
    g.li(_out(fall), halo, 0)
    g.li(g.v(glow), halo, 1)

    total = g.math("ADD", x=x - 660, y=-3400)
    g.li(_out(disc), total, 0)
    g.li(_out(halo), total, 1)
    gate = g.math("MULTIPLY", x=x - 480, y=-3400, label=t("graph.gate"))
    g.li(_out(total), gate, 0)
    g.li(g.v(on), gate, 1)

    tinted = g.mix("MULTIPLY", 1.0, x - 300, -3400, prefix + "Tint")
    g.li(g.v(color), tinted, MIX_A_C)
    g.li(_out(gate), tinted, MIX_B_C)

    added = g.mix("ADD", 1.0, x - 100, 200, prefix + "Mix", t("sky." + key))
    g.li(col, added, MIX_A_C)
    g.li(_out(tinted, index=MIX_OUT_C), added, MIX_B_C)
    return _out(added, index=MIX_OUT_C)


def _apply_phase(g, mask, view, direction, phase_ident, x):
    """Terminateur de la lune, balaye par la phase.

    On mesure la position du point vu le long de l'axe est du disque, puis
    on coupe a la hauteur voulue. Ce n'est pas de l'astronomie: c'est un
    croissant qui se regle a la main et qui se lit comme une lune.
    """
    up = _new(g.nt, "ShaderNodeCombineXYZ", x - 400, -4000, "CYM_Sky_MoonUp")
    up.inputs[2].default_value = 1.0
    east = g.vmath("CROSS_PRODUCT", x - 220, -4000, "CYM_Sky_MoonEast")
    g.li(_out(up), east, 0)
    g.li(direction, east, 1)
    east_n = g.vmath("NORMALIZE", x - 40, -4000, "CYM_Sky_MoonEastN")
    g.li(_out(east, "Vector"), east_n, 0)

    proj = g.vmath("DOT_PRODUCT", x + 140, -4000, "CYM_Sky_MoonProj")
    g.li(view, proj, 0)
    g.li(_out(east_n, "Vector"), proj, 1)

    # Normalisation par le rayon apparent, pour que la phase garde le meme
    # sens quelle que soit la taille de la lune.
    rad = g.math("MULTIPLY", b=DEG, x=x + 140, y=-4200)
    g.li(g.v("CYM_Sky_MoonSize"), rad, 0)
    sin_r = g.math("SINE", x=x + 320, y=-4200)
    g.li(_out(rad), sin_r, 0)
    safe = g.math("MAXIMUM", b=0.0005, x=x + 500, y=-4200)
    g.li(_out(sin_r), safe, 0)
    norm = g.math("DIVIDE", x=x + 320, y=-4000)
    g.li(_out(proj, "Value", 1), norm, 0)
    g.li(_out(safe), norm, 1)

    lit = g.mr(-1.0, 1.0, 1.0, 0.0, "SMOOTHSTEP", x + 500, -4000,
               "CYM_Sky_MoonPhaseMask")
    lo = g.math("SUBTRACT", b=0.18, x=x + 320, y=-4400)
    g.li(g.v(phase_ident), lo, 0)
    hi = g.math("ADD", b=0.18, x=x + 320, y=-4560)
    g.li(g.v(phase_ident), hi, 0)
    g.li(_out(norm), lit, 0)
    g.li(_out(lo), lit, 1)
    g.li(_out(hi), lit, 2)

    out = g.math("MULTIPLY", x=x + 700, y=-3400, label=t("prop.moon.phase"))
    g.li(mask, out, 0)
    g.li(_out(lit), out, 1)
    return _out(out)


# ---------------------------------------------------------------- projection

def build_ground_material(values=None, name=GROUND_MATERIAL):
    """Materiau qui projette le ciel sur de la geometrie.

    La direction n'est plus celle du regard mais celle qui va du point de
    vue vers le point ombre. Sur un plan pose sous la scene, cela donne la
    couleur de sol tout pres et la couleur d'horizon au loin, exactement
    celles du fond: la ligne d'horizon se referme d'elle meme.
    """
    ng = tree()
    if ng is None:
        return None
    merged = P.sky_defaults()
    if values:
        merged.update({k: v for k, v in values.items() if k in merged})

    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = _new(nt, "ShaderNodeOutputMaterial", 700, 0, "CYM_Ground_Out")
    emi = _new(nt, "ShaderNodeEmission", 500, 0, "CYM_Ground_Emission")
    grp = _new(nt, "ShaderNodeGroup", 240, 0, "CYM_Ground_Sky")
    if grp is None:
        return mat
    grp.node_tree = ng
    grp.width = 240

    geo = _new(nt, "ShaderNodeNewGeometry", -700, 0, "CYM_Ground_Geo")
    hgt = _new(nt, "ShaderNodeValue", -700, -300, "CYM_SkyGround_Height",
               t("prop.ground.height"))
    hgt.outputs[0].default_value = float(merged.get("ground.height", 1.6))
    scl = _new(nt, "ShaderNodeValue", -700, -420, "CYM_SkyGround_Scale",
               t("prop.ground.scale"))
    scl.outputs[0].default_value = float(merged.get("ground.scale", 1.0))

    center = _new(nt, "ShaderNodeCombineXYZ", -500, -300, "CYM_Ground_Center")
    axes = _new(nt, "ShaderNodeCombineXYZ", -500, -540, "CYM_Ground_Axes")
    axes.inputs[2].default_value = 1.0

    sub = _new(nt, "ShaderNodeVectorMath", -300, 0, "CYM_Ground_Offset")
    sub.operation = "SUBTRACT"
    scale = _new(nt, "ShaderNodeVectorMath", -120, 0, "CYM_Ground_Stretch")
    scale.operation = "MULTIPLY"
    norm = _new(nt, "ShaderNodeVectorMath", 60, 0, "CYM_Ground_Dir")
    norm.operation = "NORMALIZE"

    links = nt.links
    try:
        links.new(hgt.outputs[0], center.inputs[2])
        links.new(scl.outputs[0], axes.inputs[0])
        links.new(scl.outputs[0], axes.inputs[1])
        links.new(geo.outputs["Position"], sub.inputs[0])
        links.new(center.outputs[0], sub.inputs[1])
        links.new(sub.outputs["Vector"], scale.inputs[0])
        links.new(axes.outputs[0], scale.inputs[1])
        links.new(scale.outputs["Vector"], norm.inputs[0])
        links.new(norm.outputs["Vector"], grp.inputs[0])
        links.new(grp.outputs["Color"], emi.inputs["Color"])
        links.new(grp.outputs["Strength"], emi.inputs["Strength"])
        links.new(emi.outputs["Emission"], out.inputs["Surface"])
    except (KeyError, RuntimeError, TypeError):
        pass
    return mat


def project_on_object(obj, values=None):
    """Pose le materiau de projection sur un objet."""
    mat = build_ground_material(values)
    if mat is None or obj is None or not hasattr(obj.data, "materials"):
        return None
    if obj.data.materials:
        obj.data.materials[0] = mat
    else:
        obj.data.materials.append(mat)
    return mat


def refresh_projections(values=None):
    """Reporte hauteur et echelle sur tous les materiaux de projection."""
    merged = P.sky_defaults()
    if values:
        merged.update({k: v for k, v in values.items() if k in merged})
    count = 0
    for mat in ground_materials():
        for node_name, key in (("CYM_SkyGround_Height", "ground.height"),
                               ("CYM_SkyGround_Scale", "ground.scale")):
            node = mat.node_tree.nodes.get(node_name)
            if node is not None:
                node.outputs[0].default_value = float(merged.get(key, 1.0))
                count += 1
    return count


# ------------------------------------------------------------------ ecriture

def _apply_sky_direct(nt, values):
    """Reglages qui ne sont pas des noeuds Value."""
    mode = values.get("base.mode", "GRADIENT")
    node = nt.nodes.get("CYM_Sky_Mode")
    if node is not None:
        node.outputs[0].default_value = 1.0 if mode == "PHYSICAL" else 0.0
    _sync_physical(nt)


def _sync_physical(nt):
    """Aligne le ciel physique sur la direction choisie.

    Ses angles sont des proprietes de noeud et non des sockets: ils ne
    peuvent pas etre branches, il faut les recopier a chaque changement.
    """
    node = nt.nodes.get("CYM_Sky_Physical")
    if node is None:
        return
    elev = nt.nodes.get("CYM_Sky_Elev")
    azim = nt.nodes.get("CYM_Sky_Azim")
    try:
        if elev is not None:
            node.sun_elevation = elev.outputs[0].default_value
        if azim is not None:
            node.sun_rotation = azim.outputs[0].default_value
    except (AttributeError, TypeError):
        pass


def set_sky(path, value):
    """Regle un parametre de ciel par son chemin, par exemple sun.intensity."""
    p = P.SKY_BY_PATH.get(path)
    nt = tree()
    if p is None:
        raise KeyError("reglage de ciel inconnu: %s" % path)
    if nt is None:
        return None
    if p.stage == "lamp":
        sync_sun_lamp()
        return value
    if p.stage == "ground":
        refresh_projections({path: value})
        return value
    if p.kind == "e":
        node = nt.nodes.get("CYM_Sky_Mode")
        if node is not None:
            node.outputs[0].default_value = (1.0 if value == "PHYSICAL"
                                             else 0.0)
        return value
    node = nt.nodes.get(p.ident) if p.ident else None
    if node is None:
        return None
    if p.kind == "c":
        node.outputs[0].default_value = tuple(value)
    else:
        node.outputs[0].default_value = (1.0 if value is True else
                                         0.0 if value is False
                                         else float(value))
    if path in ("celestial.elevation", "celestial.azimuth"):
        _sync_physical(nt)
        sync_sun_lamp()
    return value


def get_sky(path):
    p = P.SKY_BY_PATH.get(path)
    nt = tree()
    if p is None or nt is None:
        return None
    node = nt.nodes.get(p.ident) if p.ident else None
    if node is None:
        return None
    value = node.outputs[0].default_value
    return tuple(value) if p.kind == "c" else value


def get_skies():
    """Etat courant de tous les reglages lisibles dans le monde."""
    out = {}
    for p in P.SKY_GRAPH_PARAMS:
        value = get_sky(p.path)
        if value is not None:
            out[p.path] = value
    return out


# ---------------------------------------------------------------- la lampe

def sun_direction(values=None):
    """Direction du corps celeste qui eclaire, en radians."""
    if values is None:
        values = get_skies()
    follow_moon = bool(values.get("lamp.follow_moon", False))
    if follow_moon:
        return (values.get("moon.elevation", 0.6),
                values.get("moon.azimuth", -1.2))
    return (values.get("celestial.elevation", 0.28),
            values.get("celestial.azimuth", 0.8))


def sync_sun_lamp(values=None):
    """Cree ou met a jour la lampe alignee sur le ciel.

    Le shader de surface lit le contraste entre une key dominante et
    l'ambiance. Un ciel sans lampe correspondante donne un rendu plat, et
    c'est le shader qu'on accuse. La lampe est donc posee ici, pas ailleurs.

    Un soleil pointe vers son axe -Z. On veut son +Z sur la direction du
    ciel, ce qui donne rotation = (pi/2 - elevation, 0, azimut + pi/2).
    """
    merged = P.sky_defaults()
    merged.update(get_skies())
    if values:
        merged.update({k: v for k, v in values.items() if k in merged})
    values = merged

    scene = bpy.context.scene
    enabled = values.get("lamp.enabled", True)
    energy = values.get("lamp.energy", 3.0)
    angle = values.get("lamp.angle", 0.035)

    obj = bpy.data.objects.get(SUN_OBJECT)
    if not enabled:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        return None

    if obj is None or obj.type != "LIGHT":
        data = bpy.data.lights.new(SUN_OBJECT + "Data", type="SUN")
        obj = bpy.data.objects.new(SUN_OBJECT, data)
        scene.collection.objects.link(obj)
    elif obj.name not in scene.collection.all_objects:
        scene.collection.objects.link(obj)

    elevation, azimuth = sun_direction(values)
    obj.rotation_euler = (math.pi / 2.0 - float(elevation), 0.0,
                          float(azimuth) + math.pi / 2.0)
    obj.data.type = "SUN"
    obj.data.energy = float(energy)
    obj.data.angle = float(angle)

    follow_moon = bool(values.get("lamp.follow_moon", False))
    color = values.get("moon.color" if follow_moon else "sun.color")
    if color:
        obj.data.color = tuple(color)[:3]
    return obj


def delete_sky():
    """Supprime ciel, lampe et materiaux de projection."""
    obj = bpy.data.objects.get(SUN_OBJECT)
    if obj is not None:
        bpy.data.objects.remove(obj, do_unlink=True)
    for mat in ground_materials():
        bpy.data.materials.remove(mat)
    w = world()
    if w is not None:
        if bpy.context.scene.world is w:
            bpy.context.scene.world = None
        bpy.data.worlds.remove(w)
    ng = tree()
    if ng is not None:
        bpy.data.node_groups.remove(ng)
