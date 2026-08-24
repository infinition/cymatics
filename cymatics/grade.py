# -*- coding: utf-8 -*-
"""
CA Grade - etage compositing du kit concept art (Blender 4.2+ / 5.x).

Le shader de surface travaille par materiau, avec la normale et la position
de chaque point. Cet etage travaille sur l'image entiere et couvre ce que le
shader ne peut pas atteindre.

La chaine, dans l'ordre de traversee:

    1  entree        exposition, niveaux, gamma, balance des blancs
    2  peinture      filtre Kuwahara anisotrope
    3  aplats        quantification de la valeur, facon cel
    4  ligne         contour depuis les passes Depth et Normal
    5  atmosphere    perspective aerienne depuis la passe Mist
    6  profondeur    flou masque par la distance au point de mise au point
    7  etalonnage    ombres / mediums / hautes lumieres, lift gain gamma
    8  halo          bloom, fog glow, streaks, ghosts, star
    9  optique       aberration chromatique et distorsion
    10 vignettage    assombrissement des bords, teintable
    11 grain         bruit de pellicule
    12 toile         trame de papier en incrustation
    13 nettete       renforcement final

Trois regles de construction, valables pour tout l'etage:

  - chaque etage est toujours construit, meme desactive. Son activation est
    un facteur de melange entre l'image d'avant et l'image d'apres, pas une
    reconstruction du graphe. Un reglage a zero se rallume sans rien casser.
  - chaque reglage flottant vit dans un noeud Value nomme, regroupe dans un
    cadre par etage en haut du graphe. Le panneau ecrit dedans, donc l'image
    se met a jour sans reconstruction.
  - chaque etape pose un noeud de sortie nomme CYM_Tap_<etage>, ce qui permet
    d'envoyer n'importe quelle etape intermediaire vers la sortie du groupe
    pour diagnostic.

Usage en script:

    import ca_grade as cg
    cg.set_mist_range(9.0, 30.0)
    cg.build_grade("jade_dusk")
    cg.set_control("outline.strength", 1.0)
    cg.set_control("grade.saturation", 1.4)
    cg.get_controls()
    cg.grade_off()
"""

import bpy

from . import params as P
from .i18n import t
from .shader import (MIX_A_C, MIX_A_F, MIX_B_C, MIX_B_F, MIX_FAC, MIX_OUT_C,
                     MIX_OUT_F)

GRADE_NAME = "CYM_Grade"

# Prefixe des noeuds de diagnostic, un par etage.
TAP_PREFIX = "CYM_Tap_"

# Hauteur de reference des tailles en pixels. Une valeur reglee ici vaut ce
# qu'elle dit sur un rendu de cette hauteur, et suit la resolution ailleurs
# quand le mode relatif est actif.
REFERENCE_HEIGHT = 1080.0

# Reglages qui ne sont pas rattaches a un etage: ils pilotent la chaine
# entiere. Poses dans leur propre cadre, en tete du graphe.
GLOBAL_CONTROLS = (
    ("CYM_RelativeSizes", 0.0, "prop.relative_sizes"),
    ("CYM_MaskSource", 0.0, "prop.mask_source"),
    ("CYM_MaskIndex", 1.0, "prop.mask_index"),
    ("CYM_MaskInvert", 0.0, "prop.mask_invert"),
    ("CYM_MaskBlur", 2.0, "prop.mask_blur"),
)

GLOBAL_DEFAULTS = {ident: default for ident, default, _ in GLOBAL_CONTROLS}

# Sorties intermediaires supplementaires, utiles pour comprendre un reglage
# qui ne fait rien: masque de ligne, facteur de brouillard, masques de tons.
EXTRA_TAPS = ("CYM_LineEdge", "CYM_FogFac", "CYM_DepthMask", "CYM_ShadowMask",
              "CYM_MidMask", "CYM_HighMask", "CYM_VignetteMask")


# ---------------------------------------------------------------- ambiances
# Un look est un jeu de valeurs par chemin de reglage. Il ne contient que ce
# qui porte l'identite, jamais la totalite des reglages: le reste garde la
# valeur en cours, donc appliquer un look n'efface pas le travail fait a
# cote. Les cinq premiers portent le meme nom que les palettes du shader.

GRADES = {
    "jade_dusk": {
        "fog.color": (0.16, 0.30, 0.38, 1.0),
        "grade.shadow_tint": (0.62, 0.76, 1.0, 1.0),
        "grade.mid_tint": (0.66, 0.72, 0.70, 1.0),
        "grade.light_tint": (1.0, 0.72, 0.38, 1.0),
        "outline.color": (0.04, 0.09, 0.12, 1.0),
        "vignette.color": (0.01, 0.03, 0.05, 1.0),
        "grade.contrast": 0.32,
        "grade.saturation": 1.18,
        "fog.strength": 0.35,
    },
    "ember_forge": {
        "fog.color": (0.34, 0.14, 0.10, 1.0),
        "grade.shadow_tint": (0.66, 0.60, 1.0, 1.0),
        "grade.mid_tint": (0.74, 0.62, 0.56, 1.0),
        "grade.light_tint": (1.0, 0.56, 0.20, 1.0),
        "outline.color": (0.10, 0.03, 0.02, 1.0),
        "vignette.color": (0.05, 0.01, 0.0, 1.0),
        "grade.contrast": 0.40,
        "grade.saturation": 1.24,
        "fog.strength": 0.32,
    },
    "arctic_night": {
        "fog.color": (0.14, 0.22, 0.40, 1.0),
        "grade.shadow_tint": (0.55, 0.70, 1.0, 1.0),
        "grade.mid_tint": (0.62, 0.70, 0.80, 1.0),
        "grade.light_tint": (0.86, 0.94, 1.0, 1.0),
        "outline.color": (0.04, 0.07, 0.14, 1.0),
        "vignette.color": (0.01, 0.02, 0.06, 1.0),
        "grade.contrast": 0.28,
        "grade.saturation": 0.94,
        "fog.strength": 0.45,
    },
    "toxic_arcane": {
        "fog.color": (0.20, 0.30, 0.18, 1.0),
        "grade.shadow_tint": (0.73, 0.58, 1.0, 1.0),
        "grade.mid_tint": (0.66, 0.72, 0.58, 1.0),
        "grade.light_tint": (0.78, 1.0, 0.45, 1.0),
        "outline.color": (0.06, 0.10, 0.05, 1.0),
        "vignette.color": (0.02, 0.04, 0.02, 1.0),
        "grade.contrast": 0.38,
        "grade.saturation": 1.32,
        "fog.strength": 0.34,
    },
    "desert_noon": {
        "fog.color": (0.52, 0.46, 0.38, 1.0),
        "grade.shadow_tint": (0.68, 0.78, 1.0, 1.0),
        "grade.mid_tint": (0.80, 0.76, 0.68, 1.0),
        "grade.light_tint": (1.0, 0.86, 0.58, 1.0),
        "outline.color": (0.14, 0.10, 0.07, 1.0),
        "vignette.color": (0.08, 0.06, 0.04, 1.0),
        "grade.contrast": 0.22,
        "grade.saturation": 1.06,
        "fog.strength": 0.26,
    },
    # Lavis a l'encre: la ligne porte l'image, la couleur ne fait qu'appoint.
    "ink_wash": {
        "fog.color": (0.72, 0.74, 0.72, 1.0),
        "grade.shadow_tint": (0.72, 0.76, 0.82, 1.0),
        "grade.mid_tint": (0.78, 0.78, 0.76, 1.0),
        "grade.light_tint": (1.0, 0.98, 0.92, 1.0),
        "outline.color": (0.05, 0.05, 0.07, 1.0),
        "vignette.color": (0.10, 0.10, 0.12, 1.0),
        "grade.contrast": 0.62,
        "grade.saturation": 0.34,
        "input.black": 0.015,
        "grade.shadow_amount": 0.55,
        "fog.strength": 0.22,
        "outline.enabled": True,
        "outline.strength": 1.0,
        "poster.enabled": True,
        "poster.steps": 5.0,
        "glare.strength": 0.12,
        "canvas.enabled": True,
        "canvas.amount": 0.35,
    },
    # Pastel: valeurs remontees, contraste faible, pas de noir franc.
    "pastel_dream": {
        "fog.color": (0.86, 0.78, 0.84, 1.0),
        "grade.shadow_tint": (0.82, 0.80, 1.0, 1.0),
        "grade.mid_tint": (0.90, 0.84, 0.86, 1.0),
        "grade.light_tint": (1.0, 0.90, 0.84, 1.0),
        "outline.color": (0.26, 0.20, 0.28, 1.0),
        "vignette.color": (0.24, 0.18, 0.24, 1.0),
        "grade.contrast": 0.06,
        "grade.saturation": 0.88,
        "grade.lift": 0.06,
        "grade.midtone": 1.18,
        "fog.strength": 0.28,
        "glare.strength": 0.55,
        "vignette.amount": 0.22,
    },
    # Acier d'orage: desature, brouillard lourd, hautes lumieres froides.
    "storm_iron": {
        "fog.color": (0.34, 0.38, 0.42, 1.0),
        "grade.shadow_tint": (0.60, 0.68, 0.84, 1.0),
        "grade.mid_tint": (0.64, 0.68, 0.72, 1.0),
        "grade.light_tint": (0.86, 0.90, 0.96, 1.0),
        "outline.color": (0.06, 0.08, 0.10, 1.0),
        "vignette.color": (0.02, 0.03, 0.04, 1.0),
        "grade.contrast": 0.44,
        "grade.saturation": 0.72,
        "grade.gain": 0.92,
        "fog.strength": 0.50,
        "grain.enabled": True,
        "grain.amount": 0.16,
    },
    # Moteur de jeu: pas de filtre peinture, brouillard franc vers la
    # couleur du ciel, saturation haute. Le rendu du client est net, c'est
    # la texture qui porte la matiere.
    "wow_ingame": {
        "fog.color": (0.56, 0.72, 0.86, 1.0),
        "grade.shadow_tint": (0.72, 0.80, 1.0, 1.0),
        "grade.mid_tint": (0.78, 0.78, 0.72, 1.0),
        "grade.light_tint": (1.0, 0.92, 0.74, 1.0),
        "outline.color": (0.08, 0.10, 0.14, 1.0),
        "vignette.color": (0.04, 0.06, 0.10, 1.0),
        "paint.enabled": False,
        "grade.contrast": 0.16,
        "grade.saturation": 1.34,
        "grade.lift": 0.012,
        "fog.strength": 0.52,
        "fog.power": 0.85,
        "glare.strength": 0.28,
        "glare.threshold": 0.90,
        "vignette.amount": 0.24,
    },
    "wow_cinematic": {
        "fog.color": (0.48, 0.62, 0.78, 1.0),
        "grade.shadow_tint": (0.66, 0.76, 1.0, 1.0),
        "grade.mid_tint": (0.76, 0.74, 0.70, 1.0),
        "grade.light_tint": (1.0, 0.88, 0.68, 1.0),
        "outline.color": (0.06, 0.08, 0.12, 1.0),
        "vignette.color": (0.02, 0.03, 0.06, 1.0),
        "paint.enabled": False,
        "grade.contrast": 0.34,
        "grade.saturation": 1.20,
        "grade.lift": 0.02,
        "fog.strength": 0.42,
        "glare.strength": 0.55,
        "glare.threshold": 0.78,
        "vignette.amount": 0.52,
        "depth.enabled": True,
        "depth.blur": 14.0,
    },
}

GRADE_KEYS = tuple(GRADES.keys())


# -------------------------------------------------------- helpers bas niveau
# Le compositeur a change de nom de noeud et de forme de socket plusieurs
# fois entre 4.2 et 5.x. Tout passe donc par des acces tolerants: un noeud
# absent desactive proprement son etage au lieu de faire echouer la
# construction entiere.

def _new(nt, idnames, x=0, y=0, name=None, label=""):
    """Cree le premier type de noeud disponible parmi idnames, sinon None."""
    if isinstance(idnames, str):
        idnames = (idnames,)
    for idname in idnames:
        try:
            node = nt.nodes.new(idname)
        except (RuntimeError, TypeError):
            continue
        node.location = (x, y)
        if name:
            node.name = name
        if label:
            node.label = label
        return node
    return None


def _seti(node, name, value):
    """Ecrit dans un socket d'entree, ou a defaut dans une propriete.

    Les menus des noeuds compositeur sont devenus des sockets en 5.x. La
    meme valeur doit pouvoir se poser des deux cotes sans que l'appelant
    ait a savoir laquelle des deux formes tourne.
    """
    if node is None:
        return False
    sock = node.inputs.get(name) if hasattr(node, "inputs") else None
    if sock is not None:
        try:
            sock.default_value = value
            return True
        except (TypeError, ValueError, AttributeError):
            pass
    attr = name.lower().replace(" ", "_")
    for candidate in (attr, "use_" + attr, attr + "_type"):
        if hasattr(node, candidate):
            try:
                setattr(node, candidate, value)
                return True
            except (TypeError, ValueError, AttributeError):
                continue
    return False


def _link(nt, from_socket, to_node, to_name):
    """Branche vers un socket nomme. Renvoie False si le socket n'existe pas."""
    if from_socket is None or to_node is None:
        return False
    sock = to_node.inputs.get(to_name)
    if sock is None:
        return False
    try:
        nt.links.new(from_socket, sock)
        return True
    except (RuntimeError, TypeError):
        return False


def _out(node, name=None, index=0):
    if node is None:
        return None
    if name is not None:
        sock = node.outputs.get(name)
        if sock is not None:
            return sock
    try:
        return node.outputs[index]
    except IndexError:
        return None


class _Graph:
    """Fabrique de noeuds sur un arbre donne. Sucre syntaxique, rien de plus."""

    def __init__(self, nt):
        self.nt = nt
        self.ctl = {}

    # -- primitives ------------------------------------------------------
    def math(self, op, a=None, b=None, x=0, y=0, name=None, label=""):
        n = _new(self.nt, ("ShaderNodeMath", "CompositorNodeMath"),
                 x, y, name, label)
        if n is None:
            return None
        n.operation = op
        if a is not None:
            n.inputs[0].default_value = a
        if b is not None:
            n.inputs[1].default_value = b
        return n

    def mix(self, blend="MIX", fac=1.0, x=0, y=0, name=None, label=""):
        n = _new(self.nt, ("ShaderNodeMix", "CompositorNodeMix"),
                 x, y, name, label)
        if n is None:
            return None
        n.data_type = "RGBA"
        n.blend_type = blend
        n.clamp_factor = True
        n.inputs[MIX_FAC].default_value = fac
        return n

    def mix_float(self, fac=0.0, x=0, y=0, name=None, label=""):
        """Melange de deux flottants. Sert aux facteurs, pas aux images."""
        n = _new(self.nt, ("ShaderNodeMix", "CompositorNodeMix"),
                 x, y, name, label)
        if n is None:
            return None
        n.data_type = "FLOAT"
        n.blend_type = "MIX"
        n.clamp_factor = True
        n.inputs[MIX_FAC].default_value = fac
        return n

    def mr(self, fmin=0.0, fmax=1.0, tmin=0.0, tmax=1.0, interp="SMOOTHSTEP",
           x=0, y=0, name=None, label=""):
        n = _new(self.nt, ("ShaderNodeMapRange", "CompositorNodeMapRange"),
                 x, y, name, label)
        if n is None:
            return None
        n.interpolation_type = interp
        n.clamp = True
        n.inputs[1].default_value = fmin
        n.inputs[2].default_value = fmax
        n.inputs[3].default_value = tmin
        n.inputs[4].default_value = tmax
        return n

    def value(self, ident, v, x, y, label=""):
        n = _new(self.nt, ("ShaderNodeValue", "CompositorNodeValue"),
                 x, y, ident, label or ident)
        if n is None:
            return None
        n.width = 190
        n.outputs[0].default_value = float(v)
        self.ctl[ident] = n.outputs[0]
        return n

    def separate(self, mode, x=0, y=0, name=None):
        n = _new(self.nt, ("CompositorNodeSeparateColor",
                           "ShaderNodeSeparateColor"), x, y, name)
        if n is not None:
            try:
                n.mode = mode
            except (TypeError, ValueError):
                pass
        return n

    def combine(self, mode, x=0, y=0, name=None):
        n = _new(self.nt, ("CompositorNodeCombineColor",
                           "ShaderNodeCombineColor"), x, y, name)
        if n is not None:
            try:
                n.mode = mode
            except (TypeError, ValueError):
                pass
        return n

    def gamma(self, x=0, y=0, name=None, label=""):
        """Noeud gamma. Ses sockets ne portent pas le meme nom partout.

        Renvoie (noeud, nom du socket image, nom du socket sortie) pour que
        l'appelant n'ait pas a savoir laquelle des deux formes il a.
        """
        n = _new(self.nt, ("ShaderNodeGamma", "CompositorNodeGamma"),
                 x, y, name, label)
        if n is None:
            return None, None, None
        in_name = "Color" if "Color" in n.inputs else "Image"
        out_name = "Color" if "Color" in n.outputs else "Image"
        return n, in_name, out_name

    def xyz(self, x=0, y=0, name=None):
        return _new(self.nt, ("ShaderNodeCombineXYZ",
                              "CompositorNodeCombineXYZ"), x, y, name)

    # -- raccourcis ------------------------------------------------------
    def link(self, from_socket, to_node, to_name):
        return _link(self.nt, from_socket, to_node, to_name)

    def link_index(self, from_socket, to_node, index):
        if from_socket is None or to_node is None:
            return False
        try:
            self.nt.links.new(from_socket, to_node.inputs[index])
            return True
        except (IndexError, RuntimeError, TypeError):
            return False

    def v(self, ident):
        """Sortie du noeud Value d'un reglage."""
        return self.ctl.get(ident)

    def mul(self, a, b, x=0, y=0, label=""):
        """Produit de deux sockets. Sert surtout aux facteurs composes."""
        n = self.math("MULTIPLY", x=x, y=y, label=label)
        self.link_index(a, n, 0)
        self.link_index(b, n, 1)
        return _out(n)

    def vec2(self, sx, sy, node, socket_name, fallback=None):
        """Branche deux scalaires sur un socket vectoriel 2D.

        Les tailles de flou et de masque sont des vecteurs. Passer par un
        Combine XYZ garde le reglage vivant au lieu de le figer a la
        construction. Si la conversion est refusee, on retombe sur une
        valeur fixe: mieux vaut un flou non reglable qu'un flou nul.
        """
        cx = self.xyz(node.location.x - 180, node.location.y - 220)
        if cx is not None:
            self.link_index(sx, cx, 0)
            self.link_index(sy, cx, 1)
            if self.link(_out(cx), node, socket_name):
                return True
            self.nt.nodes.remove(cx)
        if fallback is not None:
            sock = node.inputs.get(socket_name)
            if sock is not None:
                try:
                    sock.default_value = (fallback, fallback)
                except (TypeError, ValueError):
                    pass
        return False


# ---------------------------------------------------------------- scene

def set_mist_range(start=9.0, depth=30.0, falloff="LINEAR"):
    """Cale la passe Mist sur la scene.

    Sans ce calage la passe sort a zero ou saturee, et le brouillard ne fait
    rien. start = distance ou le brouillard commence, depth = distance sur
    laquelle il monte a fond. C'est le seul reglage de l'etage qui vit hors
    du groupe, parce qu'il appartient au monde et non a l'image.
    """
    world = bpy.context.scene.world
    if world is None:
        return None
    ms = world.mist_settings
    ms.use_mist = True
    ms.start = start
    ms.depth = depth
    ms.falloff = falloff
    return ms


# Passes lues par la chaine. Sans elles plusieurs etages sont muets, et le
# symptome est le meme dans tous les cas: un reglage qui ne fait rien.
REQUIRED_PASSES = ("use_pass_mist", "use_pass_z", "use_pass_normal",
                   "use_pass_object_index", "use_pass_material_index",
                   "use_pass_cryptomatte_object",
                   "use_pass_cryptomatte_material")


def _enable_passes(scene):
    for vl in scene.view_layers:
        for attr in REQUIRED_PASSES:
            if hasattr(vl, attr):
                try:
                    setattr(vl, attr, True)
                except (AttributeError, TypeError):
                    continue


# ------------------------------------------------------------ construction

def build_grade(preset=None, values=None, assign=True, skip_disabled=False):
    """Construit l'etage compositing et le pose sur la scene.

    preset          nom d'un look de GRADES, applique par dessus les defauts
    values          surcharges {chemin: valeur}, prioritaires sur le look
    assign          attache le groupe a la scene une fois construit
    skip_disabled   ne construit pas les etages desactives. Le graphe est
                    plus leger, mais rallumer un etage demande alors une
                    reconstruction. Utile sur les scenes lourdes seulement.
    """
    # Les reglages globaux et le nom de masque vivent dans le meme
    # dictionnaire que les reglages d'etage: un seul jeu de valeurs traverse
    # la construction, et le filtrage ci dessous rejette tout ce qui n'a pas
    # de defaut declare.
    merged = P.defaults()
    merged.update(GLOBAL_DEFAULTS)
    merged["mask_id"] = ""
    if preset:
        merged.update(GRADES.get(preset, {}))
    if values:
        merged.update({k: v for k, v in values.items() if k in merged})

    scene = bpy.context.scene
    _enable_passes(scene)

    nt = bpy.data.node_groups.get(GRADE_NAME)
    if nt is None:
        nt = bpy.data.node_groups.new(GRADE_NAME, "CompositorNodeTree")
    nt.nodes.clear()
    nt.interface.clear()
    nt.interface.new_socket("Image", in_out="INPUT",
                            socket_type="NodeSocketColor")
    nt.interface.new_socket("Image", in_out="OUTPUT",
                            socket_type="NodeSocketColor")

    g = _Graph(nt)
    gi = _new(nt, "NodeGroupInput", -2600, 0)
    go = _new(nt, "NodeGroupOutput", 3600, 0, name="CYM_Output")

    rl = _new(nt, "CompositorNodeRLayers", -2600, -900, name="CYM_Passes")
    if rl is not None:
        rl.scene = scene

    _build_controls(g, merged)
    _build_globals(g, merged)

    img = _out(gi)
    ctx = _Context(g, rl, merged, skip_disabled, ref_image=img)
    ctx.matte = _build_matte(ctx, merged)

    for stage in P.STAGES:
        builder = _STAGE_BUILDERS.get(stage.key)
        if builder is None:
            continue
        if skip_disabled and not merged.get(stage.key + ".enabled", True):
            continue
        produced = builder(ctx, img)
        if produced is not None:
            img = produced

    if go is not None and img is not None:
        try:
            nt.links.new(img, go.inputs[0])
        except (RuntimeError, IndexError):
            pass

    _apply_direct(nt, merged)
    _apply_colors(nt, merged)

    if assign:
        scene.use_nodes = True
        scene.compositing_node_group = nt
    return nt


class _Context:
    """Etat partage entre les constructeurs d'etage."""

    __slots__ = ("g", "rl", "val", "skip", "x", "ref_image", "matte")

    def __init__(self, g, rl, values, skip, ref_image=None):
        self.g = g
        self.rl = rl
        self.val = values
        self.skip = skip
        self.x = -2400
        self.ref_image = ref_image
        self.matte = None

    def advance(self, dx=460):
        self.x += dx
        return self.x

    def pass_socket(self, name):
        return _out(self.rl, name) if self.rl is not None else None

    def size(self, ident, dimension="Y", y=-1900):
        """Taille en pixels, absolue ou relative a la resolution.

        Un rayon en pixels regle sur un rendu d'apercu ne veut plus rien dire
        sur un rendu final quatre fois plus grand: la touche de peinture
        devient invisible et la ligne un cheveu. En mode relatif la valeur
        est lue comme des pixels a REFERENCE_HEIGHT, et suit ensuite la
        hauteur reelle de l'image.

        Les deux chemins sont construits et melanges par un interrupteur,
        donc basculer d'un mode a l'autre ne demande pas de reconstruction.
        """
        g = self.g
        raw = g.v(ident)
        rel = _new(g.nt, "CompositorNodeRelativeToPixel", self.x - 200, y,
                   ident + "Rel")
        if rel is None or raw is None:
            return raw
        try:
            rel.data_type = "FLOAT"
            rel.reference_dimension = dimension
        except (TypeError, ValueError):
            pass

        frac = g.math("DIVIDE", b=REFERENCE_HEIGHT, x=self.x - 400, y=y,
                      label=t("graph.relative"))
        g.link_index(raw, frac, 0)
        # L'entree flottante est la seconde: la premiere est la variante
        # vectorielle du meme noeud.
        g.link_index(_out(frac), rel, 1)
        g.link_index(self.ref_image, rel, 2)

        out = g.mix_float(0.0, self.x - 20, y, ident + "Size")
        if out is None:
            return raw
        g.link_index(g.v("CYM_RelativeSizes"), out, MIX_FAC)
        g.link_index(raw, out, MIX_A_F)
        g.link_index(_out(rel, index=0), out, MIX_B_F)
        return _out(out, index=MIX_OUT_F)

    def bypass(self, stage, before, after, extra=None, y=0):
        """Melange l'image d'avant et celle d'apres selon l'interrupteur.

        C'est ce qui permet d'eteindre un etage sans reconstruire: le graphe
        reste entier, seul le facteur tombe a zero. Le masque se branche au
        meme endroit: restreindre un etage revient a faire tomber son facteur
        partout sauf sur le masque.
        """
        g = self.g
        if after is None:
            return before
        fac = g.v(_enable_ident(stage))
        if extra is not None and fac is not None:
            fac = g.mul(fac, extra, self.x + 200, y - 320,
                        label=t("graph.gate"))
        fac = self._masked(stage, fac, y)
        node = g.mix("MIX", 0.0, self.x + 320, y, TAP_PREFIX + stage,
                     t("stage." + stage))
        if node is None:
            return after
        g.link_index(fac, node, MIX_FAC)
        g.link_index(before, node, MIX_A_C)
        g.link_index(after, node, MIX_B_C)
        self.advance()
        return _out(node, index=MIX_OUT_C)

    def _masked(self, stage, fac, y):
        """Restreint un facteur au masque, si l'etage le demande."""
        g = self.g
        ident = _mask_ident(stage)
        if self.matte is None or ident is None or g.v(ident) is None:
            return fac
        gate = g.mix_float(0.0, self.x + 100, y - 480, "CYM_Gate_" + stage)
        if gate is None:
            return fac
        gate.inputs[MIX_A_F].default_value = 1.0
        g.link_index(g.v(ident), gate, MIX_FAC)
        g.link_index(self.matte, gate, MIX_B_F)
        return g.mul(fac, _out(gate, index=MIX_OUT_F), self.x + 260, y - 480,
                     label=t("graph.mask"))


def _enable_ident(stage):
    return _prop_ident(stage, "enabled")


def _mask_ident(stage):
    return _prop_ident(stage, "masked")


def _prop_ident(stage, prop):
    for p in P.stage_params(stage):
        if p.prop == prop:
            return p.ident
    return None


def _build_controls(g, values):
    """Pose un noeud Value par reglage flottant, en cadres par etage.

    Le cadre est ce qui rend le groupe lisible une fois ouvert au Tab: les
    reglages sont ranges dans le meme ordre que les panneaux de la barre N.
    """
    x0, y0 = -2600, 2400
    for i, stage in enumerate(P.STAGES):
        frame = _new(g.nt, "NodeFrame", 0, 0, name="CYM_Frame_" + stage.key)
        if frame is not None:
            frame.label = t("stage." + stage.key)
            frame.label_size = 22
            frame.shrink = True
        col_x = x0 + (i % 5) * 260
        col_y = y0 - (i // 5) * 900
        row = 0
        for p in P.stage_params(stage.key, kinds=("v", "b")):
            node = g.value(p.ident, _num(values.get(p.path, p.default)),
                           col_x, col_y - row * 105, t(p.key))
            if node is not None and frame is not None:
                node.parent = frame
            row += 1


def _build_globals(g, values):
    """Pose les reglages qui ne dependent d'aucun etage."""
    frame = _new(g.nt, "NodeFrame", 0, 0, name="CYM_Frame_global")
    if frame is not None:
        frame.label = t("group.global")
        frame.label_size = 22
        frame.shrink = True
    for i, (ident, default, key) in enumerate(GLOBAL_CONTROLS):
        node = g.value(ident, values.get(ident, default), -2600,
                       2700 - i * 105, t(key))
        if node is not None and frame is not None:
            node.parent = frame


def _build_matte(ctx, values):
    """Construit le masque de restriction et renvoie sa sortie.

    Quatre sources coexistent dans le graphe, choisies par un index plutot
    que par une reconstruction: cryptomatte objet, cryptomatte materiau,
    index d'objet, index de materiau. Changer de source reste donc immediat.

    Le cryptomatte est le choix par defaut parce qu'il se designe par nom et
    ne demande de toucher a aucun objet. Les index sont la pour les scenes
    ou l'on prefere marquer explicitement ce qui appartient au premier plan.
    """
    g = ctx.g
    scene = bpy.context.scene
    x, y = -2100, -2400

    matte = None
    sources = {}

    for key, layer, dy in (("CRYPTO_OBJECT", "CryptoObject", 0),
                           ("CRYPTO_MATERIAL", "CryptoMaterial", -240)):
        node = _new(g.nt, "CompositorNodeCryptomatteV2", x, y + dy,
                    "CYM_Crypto_" + key)
        if node is None:
            continue
        try:
            node.source = "RENDER"
            node.scene = scene
            node.layer_name = layer
            node.matte_id = str(values.get("mask_id", "") or "")
        except (TypeError, ValueError, AttributeError):
            pass
        sources[key] = _out(node, "Matte")

    for key, pass_name, dy in (("INDEX_OBJECT", "IndexOB", -480),
                               ("INDEX_MATERIAL", "IndexMA", -640)):
        src = ctx.pass_socket(pass_name)
        if src is None:
            continue
        node = _new(g.nt, "CompositorNodeIDMask", x, y + dy,
                    "CYM_IdMask_" + key)
        if node is None:
            continue
        _seti(node, "Anti-Alias", True)
        g.link_index(src, node, 0)
        g.link(g.v("CYM_MaskIndex"), node, "Index")
        sources[key] = _out(node, "Alpha")

    # Aiguillage par index. Un masque plein sert de base: source NONE laisse
    # donc passer la totalite de l'image, et un etage marque reste entier.
    base = g.math("ADD", a=1.0, b=0.0, x=x + 220, y=y + 120,
                  label=t("graph.matte_full"))
    matte = _out(base)
    for key, socket in sources.items():
        index = P.MASK_SOURCE_INDEX.get(key)
        if index is None or socket is None:
            continue
        eq = g.math("COMPARE", b=float(index), x=x + 220, y=y - index * 150)
        eq.inputs[2].default_value = 0.1
        g.link_index(g.v("CYM_MaskSource"), eq, 0)
        pick = g.mix_float(0.0, x + 400, y - index * 150,
                           "CYM_MattePick_" + key)
        g.link_index(_out(eq), pick, MIX_FAC)
        g.link_index(matte, pick, MIX_A_F)
        g.link_index(socket, pick, MIX_B_F)
        matte = _out(pick, index=MIX_OUT_F)

    inv = g.math("SUBTRACT", a=1.0, x=x + 620, y=y - 200,
                 label=t("prop.mask_invert"))
    g.link_index(matte, inv, 1)
    flip = g.mix_float(0.0, x + 800, y, "CYM_MatteInvert")
    g.link_index(g.v("CYM_MaskInvert"), flip, MIX_FAC)
    g.link_index(matte, flip, MIX_A_F)
    g.link_index(_out(inv), flip, MIX_B_F)
    matte = _out(flip, index=MIX_OUT_F)

    # Un masque a bord dur decoupe au ciseau, ce qui se voit immediatement
    # sur du brouillard ou du flou. Le flou lui rend une frontiere plausible.
    blur = _new(g.nt, "CompositorNodeBlur", x + 980, y, "CYM_MatteBlur")
    if blur is not None:
        _seti(blur, "Type", "Fast Gaussian")
        g.link(matte, blur, "Image")
        g.vec2(g.v("CYM_MaskBlur"), g.v("CYM_MaskBlur"), blur, "Size",
               fallback=2.0)
        matte = _out(blur, "Image") or matte

    final = g.math("MINIMUM", b=1.0, x=x + 1160, y=y, name="CYM_Matte",
                   label=t("group.mask"))
    g.link_index(matte, final, 0)
    return _out(final)


def _num(v):
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


# ------------------------------------------------------------ les etages
# Chaque constructeur recoit le contexte et l'image entrante, et renvoie
# l'image sortante. Il ne suppose jamais qu'un noeud a pu etre cree: si le
# type manque dans cette version de Blender, l'etage se contente de laisser
# passer l'image.

def _stage_input(ctx, img):
    g, x = ctx.g, ctx.x

    expo = _new(g.nt, "CompositorNodeExposure", x, 0, "CYM_ExposureNode")
    if expo is not None:
        g.link(img, expo, "Image")
        g.link(g.v("CYM_Exposure"), expo, "Exposure")
        cur = _out(expo, "Image")
    else:
        cur = img

    # Niveaux: (image - noir) / (blanc - noir). Un simple contraste ne sait
    # pas poser un point noir, et c'est lui qui donne la matiere.
    sub = g.mix("SUBTRACT", 1.0, x + 200, 0, "CYM_BlackSub", t("graph.black"))
    g.link_index(cur, sub, MIX_A_C)
    g.link_index(g.v("CYM_Black"), sub, MIX_B_C)

    span = g.math("SUBTRACT", x=x + 200, y=-260, label=t("graph.span"))
    g.link_index(g.v("CYM_White"), span, 0)
    g.link_index(g.v("CYM_Black"), span, 1)
    span_safe = g.math("MAXIMUM", b=0.001, x=x + 380, y=-260)
    g.link_index(_out(span), span_safe, 0)

    div = g.mix("DIVIDE", 1.0, x + 380, 0, "CYM_WhiteDiv", t("graph.white"))
    g.link_index(_out(sub, index=MIX_OUT_C), div, MIX_A_C)
    g.link_index(_out(span_safe), div, MIX_B_C)
    cur = _out(div, index=MIX_OUT_C)

    gam, gin, gout = g.gamma(x + 560, 0, "CYM_GammaNode", t("prop.input.gamma"))
    if gam is not None:
        g.link(cur, gam, gin)
        g.link(g.v("CYM_Gamma"), gam, "Gamma")
        cur = _out(gam, gout)

    # Balance des blancs: gains R et B opposes pour la temperature, gain V
    # pour la teinte. Approximation suffisante en NPR, et surtout vivante.
    kr = g.math("MULTIPLY_ADD", b=0.35, x=x + 740, y=-320, label="R")
    kr.inputs[2].default_value = 1.0
    g.link_index(g.v("CYM_Temp"), kr, 0)
    kb = g.math("MULTIPLY_ADD", b=-0.35, x=x + 740, y=-480, label="B")
    kb.inputs[2].default_value = 1.0
    g.link_index(g.v("CYM_Temp"), kb, 0)
    kg = g.math("MULTIPLY_ADD", b=0.25, x=x + 740, y=-640, label="G")
    kg.inputs[2].default_value = 1.0
    g.link_index(g.v("CYM_TintWB"), kg, 0)

    wb = g.combine("RGB", x + 920, -420, "CYM_WhiteBalance")
    g.link_index(_out(kr), wb, 0)
    g.link_index(_out(kg), wb, 1)
    g.link_index(_out(kb), wb, 2)

    wbm = g.mix("MULTIPLY", 1.0, x + 920, 0, "CYM_WhiteBalanceMix",
                t("graph.white_balance"))
    g.link_index(cur, wbm, MIX_A_C)
    g.link_index(_out(wb), wbm, MIX_B_C)
    cur = _out(wbm, index=MIX_OUT_C)

    ctx.x = x + 1000
    return ctx.bypass("input", img, cur)


def _stage_paint(ctx, img):
    g, x = ctx.g, ctx.x
    kw = _new(g.nt, "CompositorNodeKuwahara", x, 0, "CYM_Paint",
              t("stage.paint"))
    if kw is None:
        return img
    g.link(img, kw, "Image")
    g.link(ctx.size("CYM_PaintSize"), kw, "Size")
    g.link(g.v("CYM_PaintSharp"), kw, "Sharpness")
    g.link(g.v("CYM_PaintEcc"), kw, "Eccentricity")
    _seti(kw, "Type", ctx.val.get("paint.kind", "Anisotropic"))
    _seti(kw, "Uniformity", int(ctx.val.get("paint.uniformity", 6)))
    return ctx.bypass("paint", img, _out(kw, "Image"))


def _stage_poster(ctx, img):
    """Quantifie la valeur en paliers. C'est le cel shading, cote image.

    Le decoupage se fait en HSV et non en RGB: quantifier les trois canaux
    separement deplace la teinte des degrades, ce qui salit les carnations.
    """
    g, x = ctx.g, ctx.x
    sep = g.separate("HSV", x, 0, "CYM_PosterSep")
    comb = g.combine("HSV", x + 720, 0, "CYM_PosterComb")
    if sep is None or comb is None:
        return img
    g.link_index(img, sep, 0)

    steps = g.math("MAXIMUM", b=2.0, x=x + 180, y=-520)
    g.link_index(g.v("CYM_PosterSteps"), steps, 0)
    span = g.math("SUBTRACT", b=1.0, x=x + 360, y=-520, label=t("graph.bands"))
    g.link_index(_out(steps), span, 0)

    def quantize(src, y, name):
        m = g.math("MULTIPLY", x=x + 180, y=y, name=name + "Mul")
        g.link_index(src, m, 0)
        g.link_index(_out(span), m, 1)
        r = g.math("ROUND", x=x + 360, y=y, name=name + "Round")
        g.link_index(_out(m), r, 0)
        d = g.math("DIVIDE", x=x + 540, y=y, name=name + "Div")
        g.link_index(_out(r), d, 0)
        g.link_index(_out(span), d, 1)
        return _out(d)

    val_q = quantize(_out(sep, "Value", 2), -260, "CYM_PosterV")
    sat_q = quantize(_out(sep, "Saturation", 1), -40, "CYM_PosterS")

    sat_mix = g.math("MULTIPLY_ADD", x=x + 540, y=140, label=t("graph.sat"))
    # sat = origine + (quantifiee - origine) * sat_steps
    sat_d = g.math("SUBTRACT", x=x + 360, y=140)
    g.link_index(sat_q, sat_d, 0)
    g.link_index(_out(sep, "Saturation", 1), sat_d, 1)
    g.link_index(_out(sat_d), sat_mix, 0)
    g.link_index(g.v("CYM_PosterSat"), sat_mix, 1)
    g.link_index(_out(sep, "Saturation", 1), sat_mix, 2)

    g.link_index(_out(sep, "Hue", 0), comb, 0)
    g.link_index(_out(sat_mix), comb, 1)
    g.link_index(val_q, comb, 2)

    ctx.x = x + 800
    return ctx.bypass("poster", img, _out(comb, "Image"),
                      extra=g.v("CYM_PosterAmt"))


def _stage_outline(ctx, img):
    """Contour tire de deux passes, combinees au maximum.

    La passe Depth attrape les silhouettes: un flou de la profondeur moins
    la profondeur isole les ruptures. Elle est aveugle aux plis internes qui
    ne changent pas la distance, d'ou la seconde detection sur la passe
    Normal, qui elle attrape les aretes vives a profondeur constante.

    Depth et non Mist: la plage de Mist sert deja au brouillard, et les deux
    reglages se marcheraient dessus. Depth brut vaut 1e10 sur le fond, d'ou
    le recadrage prealable par la plage de profondeur.
    """
    g, x = ctx.g, ctx.x
    depth = ctx.pass_socket("Depth") or ctx.pass_socket("Z")
    if depth is None:
        return img

    zc = g.mr(0.0, 40.0, 0.0, 1.0, "LINEAR", x, -900, "CYM_LineDepthRange")
    g.link_index(depth, zc, 0)
    g.link_index(g.v("CYM_LineRange"), zc, 2)

    blur = _new(g.nt, "CompositorNodeBlur", x + 200, -900, "CYM_LineBlur")
    if blur is None:
        return img
    _seti(blur, "Type", "Gaussian")
    g.link(_out(zc), blur, "Image")
    line_px = ctx.size("CYM_LineWidth", y=-2100)
    g.vec2(line_px, line_px, blur, "Size",
           fallback=ctx.val.get("outline.thickness", 3.0))

    d = g.math("SUBTRACT", x=x + 400, y=-900)
    g.link_index(_out(blur, "Image"), d, 0)
    g.link_index(_out(zc), d, 1)
    da = g.math("ABSOLUTE", x=x + 580, y=-900)
    g.link_index(_out(d), da, 0)

    lm = g.mr(0.004, 0.030, 0.0, 1.0, "SMOOTHSTEP", x + 760, -900,
              "CYM_LineThreshold")
    g.link_index(_out(da), lm, 0)
    g.link_index(g.v("CYM_LineLo"), lm, 1)
    g.link_index(g.v("CYM_LineHi"), lm, 2)
    edge = _out(lm)

    # Aretes internes par la passe Normal. Un filtre Sobel sur la normale
    # sort la ou l'orientation change vite, meme a profondeur constante.
    normal = ctx.pass_socket("Normal")
    if normal is not None:
        filt = _new(g.nt, "CompositorNodeFilter", x + 200, -1400,
                    "CYM_LineNormalFilter")
        if filt is not None:
            _seti(filt, "Type", "Sobel")
            if hasattr(filt, "filter_type"):
                try:
                    filt.filter_type = "SOBEL"
                except (TypeError, ValueError):
                    pass
            _seti(filt, "Factor", 1.0)
            _seti(filt, "Fac", 1.0)
            g.link(normal, filt, "Image")
            nbw = g.mr(0.0, 1.0, 0.0, 1.0, "LINEAR", x + 400, -1400,
                       "CYM_LineNormalRange")
            g.link_index(_out(filt, "Image"), nbw, 0)
            g.link_index(g.v("CYM_LineNrmThr"), nbw, 1)
            namt = g.math("MULTIPLY", x=x + 580, y=-1400)
            g.link_index(_out(nbw), namt, 0)
            g.link_index(g.v("CYM_LineNrmAmt"), namt, 1)
            comb = g.math("MAXIMUM", x=x + 760, y=-1180,
                          label=t("graph.edges"))
            g.link_index(edge, comb, 0)
            g.link_index(_out(namt), comb, 1)
            edge = _out(comb)

    soft = _new(g.nt, "CompositorNodeBlur", x + 940, -1180, "CYM_LineSoften")
    if soft is not None:
        _seti(soft, "Type", "Fast Gaussian")
        g.link(edge, soft, "Image")
        soft_px = ctx.size("CYM_LineSoft", y=-2250)
        g.vec2(soft_px, soft_px, soft, "Size",
               fallback=ctx.val.get("outline.softness", 1.0))
        edge = _out(soft, "Image") or edge

    lf = g.math("MULTIPLY", x=x + 1120, y=-1180, name="CYM_LineEdge",
                label=t("graph.line_mask"))
    g.link_index(edge, lf, 0)
    g.link_index(g.v("CYM_Line"), lf, 1)

    lmix = g.mix("MIX", 0.0, x + 1300, 0, "CYM_LineMix", t("stage.outline"))
    lmix.inputs[MIX_B_C].default_value = ctx.val.get(
        "outline.color", (0.04, 0.09, 0.12, 1.0))
    g.link_index(_out(lf), lmix, MIX_FAC)
    g.link_index(img, lmix, MIX_A_C)

    ctx.x = x + 1380
    return ctx.bypass("outline", img, _out(lmix, index=MIX_OUT_C))


def _stage_fog(ctx, img):
    g, x = ctx.g, ctx.x
    mist = ctx.pass_socket("Mist")
    if mist is None:
        return img

    pw = g.math("POWER", x=x, y=-420, label=t("graph.fog_curve"))
    g.link_index(mist, pw, 0)
    g.link_index(g.v("CYM_FogPow"), pw, 1)

    ff = g.math("MULTIPLY", x=x + 180, y=-420, name="CYM_FogFac")
    g.link_index(_out(pw), ff, 0)
    g.link_index(g.v("CYM_Fog"), ff, 1)

    fmix = g.mix("MIX", 0.0, x + 360, 0, "CYM_FogMix", t("stage.fog"))
    fmix.inputs[MIX_B_C].default_value = ctx.val.get(
        "fog.color", (0.16, 0.30, 0.38, 1.0))
    g.link_index(_out(ff), fmix, MIX_FAC)
    g.link_index(img, fmix, MIX_A_C)

    ctx.x = x + 440
    return ctx.bypass("fog", img, _out(fmix, index=MIX_OUT_C))


def _stage_depth(ctx, img):
    """Flou masque par la distance au point de mise au point.

    Ce n'est pas une simulation d'objectif: le rayon de flou est constant,
    seule son opacite suit la profondeur. En NPR c'est ce qu'on veut, un
    vrai bokeh reintroduit le rendu photo que le reste de la chaine defait.
    """
    g, x = ctx.g, ctx.x
    depth = ctx.pass_socket("Depth") or ctx.pass_socket("Z")
    if depth is None:
        return img

    d = g.math("SUBTRACT", x=x, y=-620)
    g.link_index(depth, d, 0)
    g.link_index(g.v("CYM_DepthFocus"), d, 1)
    da = g.math("ABSOLUTE", x=x + 180, y=-620)
    g.link_index(_out(d), da, 0)

    m = g.mr(0.0, 18.0, 0.0, 1.0, "SMOOTHSTEP", x + 360, -620, "CYM_DepthMask")
    g.link_index(_out(da), m, 0)
    g.link_index(g.v("CYM_DepthRange"), m, 2)

    fac = g.math("MULTIPLY", x=x + 540, y=-620, label=t("graph.gate"))
    g.link_index(_out(m), fac, 0)
    g.link_index(g.v("CYM_DepthAmt"), fac, 1)

    blur = _new(g.nt, "CompositorNodeBlur", x + 360, -260, "CYM_DepthBlurNode")
    if blur is None:
        return img
    _seti(blur, "Type", "Fast Gaussian")
    g.link(img, blur, "Image")
    depth_px = ctx.size("CYM_DepthBlur", y=-2100)
    g.vec2(depth_px, depth_px, blur, "Size",
           fallback=ctx.val.get("depth.blur", 12.0))

    mixn = g.mix("MIX", 0.0, x + 720, 0, "CYM_DepthMix", t("stage.depth"))
    g.link_index(_out(fac), mixn, MIX_FAC)
    g.link_index(img, mixn, MIX_A_C)
    g.link_index(_out(blur, "Image"), mixn, MIX_B_C)

    ctx.x = x + 800
    return ctx.bypass("depth", img, _out(mixn, index=MIX_OUT_C))


def _stage_grade(ctx, img):
    """Etalonnage en trois zones plus lift, gain et gamma.

    Les masques sont tires de la luminance de l'image en cours et non d'une
    passe: c'est ce qui permet de placer les tons apres le brouillard et la
    ligne, donc sur ce que le spectateur voit reellement.
    """
    g, x = ctx.g, ctx.x
    val = ctx.val

    sm = g.mr(0.0, 0.30, 1.0, 0.0, "SMOOTHSTEP", x, -520, "CYM_ShadowMask")
    g.link_index(img, sm, 0)
    g.link_index(g.v("CYM_ShadowRange"), sm, 2)

    hm = g.mr(0.48, 1.0, 0.0, 1.0, "SMOOTHSTEP", x, -760, "CYM_HighMask")
    g.link_index(img, hm, 0)
    g.link_index(g.v("CYM_HighRange"), hm, 1)

    # Mediums: ce qui n'est ni ombre ni haute lumiere.
    n_sh = g.math("SUBTRACT", a=1.0, x=x + 180, y=-520)
    g.link_index(_out(sm), n_sh, 1)
    n_hi = g.math("SUBTRACT", a=1.0, x=x + 180, y=-760)
    g.link_index(_out(hm), n_hi, 1)
    mm = g.math("MULTIPLY", x=x + 360, y=-640, name="CYM_MidMask")
    g.link_index(_out(n_sh), mm, 0)
    g.link_index(_out(n_hi), mm, 1)

    # Trois zones traitees a l'identique: teinter une copie, puis la
    # reinjecter selon le masque et le dosage de la zone. Le mode de melange
    # change seul, parce qu'une ombre se teinte en multipliant et une haute
    # lumiere en ecran, sinon la valeur derive.
    zones = (
        ("CYM_ShadowGrade", "MULTIPLY", "CYM_ShadowTint", _out(sm),
         "CYM_ShadowAmt", "grade.shadow_tint", (0.62, 0.76, 1.0, 1.0),
         "prop.grade.shadow_tint"),
        ("CYM_MidGrade", "SOFT_LIGHT", "CYM_MidTint", _out(mm),
         "CYM_MidAmt", "grade.mid_tint", (0.72, 0.70, 0.66, 1.0),
         "prop.grade.mid_tint"),
        ("CYM_HighGrade", "SCREEN", "CYM_LightTint", _out(hm),
         "CYM_HighAmt", "grade.light_tint", (1.0, 0.72, 0.38, 1.0),
         "prop.grade.light_tint"),
    )
    cur = img
    for name, blend, tint_ident, mask, amount_ident, key, default, label in \
            zones:
        tint = g.mix(blend, 1.0, x + 140, 0, tint_ident, t(label))
        tint.inputs[MIX_B_C].default_value = val.get(key, default)
        g.link_index(cur, tint, MIX_A_C)

        fac = g.math("MULTIPLY", x=x + 140, y=-260, label=t("graph.gate"))
        g.link_index(mask, fac, 0)
        g.link_index(g.v(amount_ident), fac, 1)

        ap = g.mix("MIX", 0.0, x + 320, 240, name, t(label))
        g.link_index(_out(fac), ap, MIX_FAC)
        g.link_index(cur, ap, MIX_A_C)
        g.link_index(_out(tint, index=MIX_OUT_C), ap, MIX_B_C)
        cur = _out(ap, index=MIX_OUT_C)
        x += 400

    gain = g.mix("MULTIPLY", 1.0, x, 0, "CYM_GainMix", t("prop.grade.gain"))
    g.link_index(cur, gain, MIX_A_C)
    g.link_index(g.v("CYM_Gain"), gain, MIX_B_C)
    lift = g.mix("ADD", 1.0, x + 200, 0, "CYM_LiftMix", t("prop.grade.lift"))
    g.link_index(_out(gain, index=MIX_OUT_C), lift, MIX_A_C)
    g.link_index(g.v("CYM_Lift"), lift, MIX_B_C)
    cur = _out(lift, index=MIX_OUT_C)

    mid, min_, mout = g.gamma(x + 400, 0, "CYM_MidtoneNode",
                              t("prop.grade.midtone"))
    if mid is not None:
        g.link(cur, mid, min_)
        g.link(g.v("CYM_Midtone"), mid, "Gamma")
        cur = _out(mid, mout)

    bc = _new(g.nt, "CompositorNodeBrightContrast", x + 580, 0, "CYM_Contrast")
    if bc is not None:
        g.link(cur, bc, "Image")
        g.link(g.v("CYM_ContrastV"), bc, "Contrast")
        cur = _out(bc, "Image")

    hs = _new(g.nt, "CompositorNodeHueSat", x + 760, 0, "CYM_Saturation")
    if hs is not None:
        g.link(cur, hs, "Image")
        g.link(g.v("CYM_SaturationV"), hs, "Saturation")
        cur = _out(hs, "Image")

    ctx.x = x + 840
    return ctx.bypass("grade", img, cur)


def _stage_ramp(ctx, img):
    """Remap par rampe: la luminance choisit la couleur.

    L'image est reduite a la palette posee dans la rampe, ce qui donne le
    duotone, la risographie, la palette limitee. C'est la stylisation la plus
    brutale de la chaine, et la seule qui puisse remplacer entierement la
    chromie du rendu.

    keep_value rend sa valeur d'origine a l'image en gardant seulement la
    teinte de la rampe: utile quand la palette ecrase le modele.
    """
    g, x = ctx.g, ctx.x
    bw = _new(g.nt, ("CompositorNodeRGBToBW", "ShaderNodeRGBToBW"), x, -420,
              "CYM_RampLum")
    ramp = _new(g.nt, "ShaderNodeValToRGB", x + 400, -420, "CYM_RampNode",
                t("stage.ramp"))
    if bw is None or ramp is None:
        return img
    g.link_index(img, bw, 0)

    # Recadrage avant la rampe: sans lui, une image qui n'atteint ni le noir
    # ni le blanc n'utilise qu'une partie de la palette.
    span = g.mr(0.0, 1.0, 0.0, 1.0, "LINEAR", x + 200, -420, "CYM_RampRange")
    g.link_index(_out(bw), span, 0)
    g.link_index(g.v("CYM_RampLo"), span, 1)
    g.link_index(g.v("CYM_RampHi"), span, 2)
    g.link_index(_out(span), ramp, 0)

    tinted = _out(ramp, "Color")

    keep = g.mix("VALUE", 0.0, x + 600, -200, "CYM_RampKeepMix",
                 t("prop.ramp.keep_value"))
    g.link_index(tinted, keep, MIX_A_C)
    g.link_index(img, keep, MIX_B_C)
    g.link_index(g.v("CYM_RampKeep"), keep, MIX_FAC)

    ctx.x = x + 700
    return ctx.bypass("ramp", img, _out(keep, index=MIX_OUT_C),
                      extra=g.v("CYM_RampAmt"))


# Palettes de depart pour la rampe. Chacune est une liste de (position,
# couleur): l'ombre en premier, la lumiere en dernier.
RAMP_PRESETS = {
    "ink_duotone": ((0.00, (0.05, 0.07, 0.12, 1.0)),
                    (0.55, (0.42, 0.48, 0.56, 1.0)),
                    (1.00, (0.96, 0.96, 0.94, 1.0))),
    "riso_blue_red": ((0.00, (0.08, 0.10, 0.32, 1.0)),
                      (0.45, (0.20, 0.36, 0.78, 1.0)),
                      (0.75, (0.92, 0.28, 0.32, 1.0)),
                      (1.00, (1.00, 0.92, 0.72, 1.0))),
    "sepia": ((0.00, (0.10, 0.07, 0.05, 1.0)),
              (0.50, (0.48, 0.34, 0.22, 1.0)),
              (1.00, (0.98, 0.92, 0.78, 1.0))),
    "moonlight": ((0.00, (0.03, 0.05, 0.12, 1.0)),
                  (0.40, (0.12, 0.22, 0.42, 1.0)),
                  (0.78, (0.42, 0.60, 0.82, 1.0)),
                  (1.00, (0.88, 0.94, 1.00, 1.0))),
    "ember": ((0.00, (0.06, 0.03, 0.06, 1.0)),
              (0.35, (0.32, 0.08, 0.10, 1.0)),
              (0.70, (0.86, 0.32, 0.10, 1.0)),
              (1.00, (1.00, 0.90, 0.62, 1.0))),
    "four_tone": ((0.00, (0.10, 0.12, 0.20, 1.0)),
                  (0.34, (0.32, 0.36, 0.44, 1.0)),
                  (0.67, (0.66, 0.62, 0.58, 1.0)),
                  (1.00, (0.98, 0.94, 0.86, 1.0))),
}

RAMP_KEYS = tuple(RAMP_PRESETS)


def ramp_node():
    nt = tree()
    return nt.nodes.get("CYM_RampNode") if nt is not None else None


def set_ramp(preset, interpolation=None):
    """Charge une palette dans la rampe. Renvoie le nombre de taquets poses."""
    node = ramp_node()
    stops = RAMP_PRESETS.get(preset)
    if node is None or not stops:
        return 0
    elements = node.color_ramp.elements
    while len(elements) > 1:
        elements.remove(elements[-1])
    first = elements[0]
    first.position, first.color = stops[0][0], stops[0][1]
    for position, color in stops[1:]:
        el = elements.new(position)
        el.color = color
    if interpolation:
        node.color_ramp.interpolation = interpolation
    return len(stops)


def _stage_glare(ctx, img):
    """Debordement des hautes lumieres.

    Les sockets presents varient selon le type choisi. Chaque branchement
    est donc tente puis oublie s'il n'existe pas, plutot que suppose.
    """
    g, x = ctx.g, ctx.x
    gl = _new(g.nt, "CompositorNodeGlare", x, 0, "CYM_Bloom", t("stage.glare"))
    if gl is None:
        return img
    g.link(img, gl, "Image")
    for ident, socket in (("CYM_BloomV", "Strength"),
                          ("CYM_BloomThr", "Threshold"),
                          ("CYM_BloomSize", "Size"),
                          ("CYM_BloomSmooth", "Smoothness"),
                          ("CYM_BloomSat", "Saturation"),
                          ("CYM_BloomFade", "Fade"),
                          ("CYM_BloomAngle", "Streaks Angle")):
        g.link(g.v(ident), gl, socket)
    _seti(gl, "Type", ctx.val.get("glare.kind", "Bloom"))
    _seti(gl, "Quality", ctx.val.get("glare.quality", "High"))
    ctx.x = x + 260
    return ctx.bypass("glare", img, _out(gl, "Image"))


def _stage_lens(ctx, img):
    g, x = ctx.g, ctx.x
    ld = _new(g.nt, "CompositorNodeLensdist", x, 0, "CYM_Lens",
              t("stage.lens"))
    if ld is None:
        return img
    _seti(ld, "Fit", True)
    _seti(ld, "Jitter", False)
    for attr, value in (("use_fit", True), ("use_jitter", False)):
        if hasattr(ld, attr):
            try:
                setattr(ld, attr, value)
            except (TypeError, ValueError):
                pass
    g.link(img, ld, "Image")
    g.link(g.v("CYM_Dispersion"), ld, "Dispersion")
    g.link(g.v("CYM_Distort"), ld, "Distortion")
    g.link(g.v("CYM_Distort"), ld, "Distort")
    ctx.x = x + 260
    return ctx.bypass("lens", img, _out(ld, "Image"))


def _stage_vignette(ctx, img):
    """Assombrissement des bords par masque elliptique floute.

    La forme est calculee et non figee: taille et rondeur pilotent les deux
    axes de l'ellipse, la douceur pilote le flou. Une vignette dure se lit
    comme un cache, une vignette large se lit comme une chute de lumiere.
    """
    g, x = ctx.g, ctx.x
    em = _new(g.nt, "CompositorNodeEllipseMask", x, -900, "CYM_VignetteShape")
    if em is None:
        return img
    _seti(em, "Position", (0.5, 0.5))

    # Largeur = taille etiree quand la rondeur baisse, hauteur = taille.
    inv_r = g.math("SUBTRACT", a=1.0, x=x - 200, y=-1120)
    g.link_index(g.v("CYM_VignetteRound"), inv_r, 1)
    wf = g.math("MULTIPLY_ADD", b=0.7, x=x - 20, y=-1120)
    wf.inputs[2].default_value = 1.0
    g.link_index(_out(inv_r), wf, 0)
    w = g.math("MULTIPLY", x=x - 20, y=-1300, label=t("graph.width"))
    g.link_index(g.v("CYM_VignetteSize"), w, 0)
    g.link_index(_out(wf), w, 1)
    g.vec2(_out(w), g.v("CYM_VignetteSize"), em, "Size",
           fallback=ctx.val.get("vignette.size", 0.65))

    vb = _new(g.nt, "CompositorNodeBlur", x + 200, -900, "CYM_VignetteBlur")
    mask = _out(em, "Mask")
    if vb is not None:
        _seti(vb, "Type", "Fast Gaussian")
        g.link(mask, vb, "Image")
        vign_px = ctx.size("CYM_VignetteSoft", y=-2100)
        g.vec2(vign_px, vign_px, vb, "Size",
               fallback=ctx.val.get("vignette.softness", 180.0))
        mask = _out(vb, "Image") or mask

    outside = g.math("SUBTRACT", a=1.0, x=x + 400, y=-900,
                     name="CYM_VignetteMask")
    g.link_index(mask, outside, 1)
    fac = g.math("MULTIPLY", x=x + 580, y=-900, label=t("graph.gate"))
    g.link_index(_out(outside), fac, 0)
    g.link_index(g.v("CYM_VignetteV"), fac, 1)

    tint = g.mix("MIX", 0.0, x + 760, -600, "CYM_VignetteTint",
                 t("prop.vignette.color"))
    tint.inputs[MIX_A_C].default_value = (1.0, 1.0, 1.0, 1.0)
    tint.inputs[MIX_B_C].default_value = ctx.val.get("vignette.color",
                                                     (0.0, 0.0, 0.0, 1.0))
    g.link_index(_out(fac), tint, MIX_FAC)

    vm = g.mix("MULTIPLY", 1.0, x + 940, 0, "CYM_VignetteApply",
               t("stage.vignette"))
    g.link_index(img, vm, MIX_A_C)
    g.link_index(_out(tint, index=MIX_OUT_C), vm, MIX_B_C)

    ctx.x = x + 1020
    return ctx.bypass("vignette", img, _out(vm, index=MIX_OUT_C))


def _texture_stage(ctx, img, stage, node_name, size_ident, amount_ident,
                   blend, scale_factor, detail, roughness, chroma_ident=None,
                   center=True, dimensions="2D"):
    """Corps commun du grain et de la toile: un bruit, un melange.

    Le bruit est pose en coordonnees image et non en coordonnees objet: la
    trame doit rester collee a l'ecran, sinon elle glisse avec la camera et
    se lit comme une texture posee sur la scene.

    center recentre le bruit autour de zero. Indispensable pour un melange
    additif, nuisible pour une incrustation qui attend une source dans
    0 a 1.
    """
    g, x = ctx.g, ctx.x
    coords = _new(g.nt, "CompositorNodeImageCoordinates", x - 400, -700,
                  node_name + "Coords")
    tn = _new(g.nt, "ShaderNodeTexNoise", x, -700, node_name)
    if tn is None:
        return img
    try:
        tn.noise_dimensions = dimensions
    except (TypeError, ValueError):
        pass
    _seti(tn, "Detail", detail)
    _seti(tn, "Roughness", roughness)
    _seti(tn, "Distortion", 0.0)
    if coords is not None:
        g.link(img, coords, "Image")
        g.link(_out(coords, "Uniform"), tn, "Vector")

    sc = g.math("MULTIPLY", b=scale_factor, x=x - 200, y=-900,
                name=node_name + "Scale")
    g.link_index(g.v(size_ident), sc, 0)
    g.link(_out(sc), tn, "Scale")

    src = _out(tn, "Factor", 0)
    if chroma_ident is not None:
        cm = g.mix("MIX", 0.0, x + 200, -700, node_name + "Chroma",
                   t("prop.grain.chroma"))
        g.link_index(src, cm, MIX_A_C)
        g.link_index(_out(tn, "Color", 1), cm, MIX_B_C)
        g.link_index(g.v(chroma_ident), cm, MIX_FAC)
        src = _out(cm, index=MIX_OUT_C)

    if center:
        # Sans recentrage le grain eclaircit l'image au lieu de la moduler.
        ctr = g.mix("SUBTRACT", 1.0, x + 400, -700, node_name + "Center")
        g.link_index(src, ctr, MIX_A_C)
        ctr.inputs[MIX_B_C].default_value = (0.5, 0.5, 0.5, 1.0)
        src = _out(ctr, index=MIX_OUT_C)

    ap = g.mix(blend, 0.0, x + 600, 0, node_name + "Mix", t("stage." + stage))
    g.link_index(img, ap, MIX_A_C)
    g.link_index(src, ap, MIX_B_C)
    g.link_index(g.v(amount_ident), ap, MIX_FAC)

    ctx.x = x + 680
    return ctx.bypass(stage, img, _out(ap, index=MIX_OUT_C))


def _stage_grain(ctx, img):
    # Sans detail ni rugosite, le bruit sort en points serres: c'est ce qui
    # se lit comme du grain de pellicule plutot que comme des nuages.
    # Quatre dimensions pour que l'animation puisse defiler sur W.
    return _texture_stage(ctx, img, "grain", "CYM_Grain", "CYM_GrainSize",
                          "CYM_GrainAmt", "ADD", scale_factor=420.0, detail=0.0,
                          roughness=0.0, chroma_ident="CYM_GrainChroma",
                          dimensions="4D")


def _stage_canvas(ctx, img):
    return _texture_stage(ctx, img, "canvas", "CYM_Canvas", "CYM_CanvasSize",
                          "CYM_CanvasAmt", "OVERLAY", scale_factor=90.0,
                          detail=4.0, roughness=0.7, center=False)


def set_grain_animation(enabled):
    """Fait defiler le grain avec le temps, ou fige la trame.

    Un grain fixe se lit comme une salissure collee a l'ecran des que
    l'image bouge. Le decalage est pilote par un pilote sur l'entree Offset,
    plutot que par des cles: rien a reposer si la duree change.
    """
    nt = tree()
    if nt is None:
        return False
    node = nt.nodes.get("CYM_Grain")
    if node is None:
        return False
    # Le bruit est en quatre dimensions: W est la dimension libre, celle
    # qu'on fait avancer avec le temps sans toucher a la trame elle meme.
    sock = node.inputs.get("W")
    if sock is None:
        return False
    try:
        sock.driver_remove("default_value")
    except (RuntimeError, TypeError):
        pass
    if not enabled:
        sock.default_value = 0.0
        return True
    try:
        fcurve = sock.driver_add("default_value")
    except (RuntimeError, TypeError):
        return False
    if isinstance(fcurve, (list, tuple)):
        fcurve = fcurve[0]
    drv = fcurve.driver
    drv.type = "SCRIPTED"
    drv.expression = "frame * 0.37"
    return True


def _stage_sharpen(ctx, img):
    """Masque flou: image + dose * (image - flou).

    Construit a la main plutot que pris sur le noeud Filter, dont le mode
    nettete a disparu du compositeur en 5.x et dont le rayon n'etait de
    toute facon pas reglable.
    """
    g, x = ctx.g, ctx.x
    blur = _new(g.nt, "CompositorNodeBlur", x, -520, "CYM_SharpBlur")
    if blur is None:
        return img
    _seti(blur, "Type", "Fast Gaussian")
    g.link(img, blur, "Image")
    sharp_px = ctx.size("CYM_SharpRadius", y=-2100)
    g.vec2(sharp_px, sharp_px, blur, "Size",
           fallback=ctx.val.get("sharpen.radius", 2.0))

    diff = g.mix("SUBTRACT", 1.0, x + 200, -520, "CYM_SharpDiff",
                 t("graph.detail"))
    g.link_index(img, diff, MIX_A_C)
    g.link_index(_out(blur, "Image"), diff, MIX_B_C)

    add = g.mix("ADD", 0.0, x + 400, 0, "CYM_SharpAdd", t("stage.sharpen"))
    g.link_index(img, add, MIX_A_C)
    g.link_index(_out(diff, index=MIX_OUT_C), add, MIX_B_C)
    g.link_index(g.v("CYM_SharpAmt"), add, MIX_FAC)

    ctx.x = x + 480
    return ctx.bypass("sharpen", img, _out(add, index=MIX_OUT_C))


_STAGE_BUILDERS = {
    "input": _stage_input,
    "paint": _stage_paint,
    "poster": _stage_poster,
    "outline": _stage_outline,
    "fog": _stage_fog,
    "depth": _stage_depth,
    "grade": _stage_grade,
    "ramp": _stage_ramp,
    "glare": _stage_glare,
    "lens": _stage_lens,
    "vignette": _stage_vignette,
    "grain": _stage_grain,
    "canvas": _stage_canvas,
    "sharpen": _stage_sharpen,
}


# ------------------------------------------------------------------ ecriture

def tree():
    return bpy.data.node_groups.get(GRADE_NAME)


def _apply_direct(nt, values):
    for p in P.DIRECT_PARAMS:
        node = nt.nodes.get(p.ident)
        if node is None:
            continue
        value = values.get(p.path, p.default)
        if p.kind == "i":
            value = int(round(float(value)))
        _seti(node, p.target, value)


def _apply_colors(nt, values):
    for p in P.COLOR_PARAMS:
        node = nt.nodes.get(p.ident)
        if node is None:
            continue
        try:
            node.inputs[MIX_B_C].default_value = tuple(
                values.get(p.path, p.default))
        except (IndexError, TypeError, ValueError):
            pass
    for p in P.SOCKET_COLOR_PARAMS:
        node = nt.nodes.get(p.ident)
        if node is None:
            continue
        _seti(node, p.target, tuple(values.get(p.path, p.default)))


def set_control(path, value):
    """Regle un parametre par son chemin, par exemple grade.saturation.

    Ecrit directement dans le graphe. L'image se met a jour sans passer par
    les proprietes de scene, ce qui rend la fonction utilisable en script
    sur un fichier ou l'addon n'est pas actif.
    """
    p = P.BY_PATH.get(path)
    nt = tree()
    if p is None:
        raise KeyError("reglage inconnu: %s" % path)
    if nt is None:
        raise RuntimeError("etage non construit: %s" % GRADE_NAME)
    node = nt.nodes.get(p.ident) if p.ident else None
    if node is None:
        return None
    if p.kind in ("v", "b"):
        node.outputs[0].default_value = _num(value)
    elif p.kind == "c":
        node.inputs[MIX_B_C].default_value = tuple(value)
    elif p.kind == "k":
        _seti(node, p.target, tuple(value))
    elif p.kind == "i":
        _seti(node, p.target, int(round(float(value))))
    elif p.kind == "e":
        _seti(node, p.target, value)
    return value


def get_control(path):
    p = P.BY_PATH.get(path)
    nt = tree()
    if p is None or nt is None:
        return None
    node = nt.nodes.get(p.ident) if p.ident else None
    if node is None:
        return None
    if p.kind in ("v", "b"):
        return node.outputs[0].default_value
    if p.kind == "c":
        return tuple(node.inputs[MIX_B_C].default_value)
    sock = node.inputs.get(p.target) if p.target else None
    if sock is None:
        return None
    value = sock.default_value
    return tuple(value) if p.kind == "k" else value


def set_global(ident, value):
    """Regle un reglage global, hors etage."""
    nt = tree()
    node = nt.nodes.get(ident) if nt is not None else None
    if node is None:
        return None
    node.outputs[0].default_value = _num(value)
    return value


def get_global(ident):
    nt = tree()
    node = nt.nodes.get(ident) if nt is not None else None
    return node.outputs[0].default_value if node is not None else None


def set_mask_id(names):
    """Designe ce que le cryptomatte doit isoler.

    names est une liste de noms separes par des virgules, exactement comme
    le champ du noeud: c'est le format que Blender attend, et le donner tel
    quel evite d'inventer une syntaxe de plus.
    """
    nt = tree()
    if nt is None:
        return None
    text = str(names or "")
    for key in ("CRYPTO_OBJECT", "CRYPTO_MATERIAL"):
        node = nt.nodes.get("CYM_Crypto_" + key)
        if node is not None:
            try:
                node.matte_id = text
            except (TypeError, ValueError, AttributeError):
                continue
    return text


def get_controls():
    """Etat courant de tous les reglages lisibles dans le graphe."""
    nt = tree()
    if nt is None:
        return {}
    out = {}
    for p in P.PARAMS:
        if p.kind == "s":
            continue
        v = get_control(p.path)
        if v is not None:
            out[p.path] = v
    return out


def apply_look(name):
    """Applique un look sur un etage deja construit. Renvoie les cles posees."""
    look = GRADES.get(name)
    if not look:
        return []
    done = []
    for path, value in look.items():
        try:
            if set_control(path, value) is not None:
                done.append(path)
        except (KeyError, RuntimeError):
            continue
    return done


# ------------------------------------------------------------- diagnostic

def taps():
    """Sorties intermediaires disponibles, dans l'ordre de la chaine."""
    nt = tree()
    if nt is None:
        return []
    out = []
    for stage in P.STAGES:
        name = TAP_PREFIX + stage.key
        if name in nt.nodes:
            out.append(name)
    out += [n for n in EXTRA_TAPS if n in nt.nodes]
    return out


def set_output(node_name=None):
    """Envoie une etape intermediaire vers la sortie du groupe.

    Sans argument, retablit la fin de chaine. Voir un masque en direct est
    le moyen le plus court de comprendre pourquoi un reglage ne fait rien.
    """
    nt = tree()
    if nt is None:
        return None
    go = nt.nodes.get("CYM_Output")
    if go is None:
        go = next((n for n in nt.nodes if n.bl_idname == "NodeGroupOutput"),
                  None)
    if go is None:
        return None
    for link in list(go.inputs[0].links):
        nt.links.remove(link)

    if node_name is None:
        node_name = TAP_PREFIX + _last_built_stage(nt)
    node = nt.nodes.get(node_name)
    if node is None:
        return None
    src = None
    for candidate in ("Image", "Result", "Value"):
        src = node.outputs.get(candidate)
        if src is not None:
            break
    if src is None:
        src = node.outputs[MIX_OUT_C] if len(node.outputs) > MIX_OUT_C \
            else node.outputs[0]
    try:
        nt.links.new(src, go.inputs[0])
    except (RuntimeError, TypeError):
        return None
    return node_name


def _last_built_stage(nt):
    for stage in reversed(P.STAGES):
        if TAP_PREFIX + stage.key in nt.nodes:
            return stage.key
    return P.STAGES[-1].key


# ------------------------------------------------------------- attachement

def grade_on():
    """Attache l'etage a la scene."""
    nt = tree()
    if nt is None:
        return None
    bpy.context.scene.use_nodes = True
    bpy.context.scene.compositing_node_group = nt
    return nt


def grade_off():
    """Detache l'etage sans le supprimer."""
    bpy.context.scene.compositing_node_group = None


def grade_delete():
    """Supprime le groupe. Retour a une scene sans etage image."""
    grade_off()
    nt = tree()
    if nt is not None:
        bpy.data.node_groups.remove(nt)
