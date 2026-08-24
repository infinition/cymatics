# -*- coding: utf-8 -*-
"""Table declarative des reglages de l'etage compositing.

Source unique de verite. Trois consommateurs la lisent:

  - grade.py construit le graphe et pose un noeud Value par reglage flottant
  - properties.py fabrique les PropertyGroup de scene par introspection
  - panels.py dessine les curseurs dans l'ordre de la table

Ajouter un reglage se fait donc en une ligne ici, plus le branchement dans
grade.py. Aucune des trois listes ne peut se desynchroniser des deux autres.

Types de reglage:
  b   booleen, pousse 0.0 ou 1.0 dans un noeud Value
  v   flottant, pousse dans un noeud Value
  c   couleur, ecrite dans le socket B d'un noeud Mix
  k   couleur, ecrite dans un socket nomme d'un noeud
  i   entier, ecrit directement dans un socket de noeud
  e   enumeration, ecrite dans un socket menu ou une propriete de noeud
  s   reglage hors graphe, traite par du code explicite
"""


class Param:
    """Un reglage. Voir l'en tete du module pour la signification des champs."""

    __slots__ = ("stage", "prop", "kind", "ident", "target", "default",
                 "mn", "mx", "soft_mn", "soft_mx", "key", "items",
                 "precision", "step", "subtype")

    def __init__(self, stage, prop, kind, default, ident=None, target=None,
                 mn=0.0, mx=1.0, soft_mn=None, soft_mx=None, key=None,
                 items=None, precision=3, step=1.0, subtype="NONE"):
        self.stage = stage
        self.prop = prop
        self.kind = kind
        self.default = default
        self.ident = ident
        self.target = target
        self.mn = mn
        self.mx = mx
        self.soft_mn = mn if soft_mn is None else soft_mn
        self.soft_mx = mx if soft_mx is None else soft_mx
        self.key = key or ("prop.%s.%s" % (stage, prop))
        self.items = items or ()
        self.precision = precision
        self.step = step
        self.subtype = subtype

    @property
    def path(self):
        return "%s.%s" % (self.stage, self.prop)

    def __repr__(self):
        return "<Param %s %s>" % (self.path, self.kind)


class Stage:
    """Un etage de la chaine. L'ordre de STAGES est l'ordre de traitement."""

    __slots__ = ("key", "icon", "closed")

    def __init__(self, key, icon, closed=False):
        self.key = key
        self.icon = icon
        self.closed = closed


# ----------------------------------------------------------------- etages
# L'ordre compte: c'est celui dans lequel l'image traverse la chaine, et
# celui dans lequel les panneaux s'empilent.

STAGES = (
    Stage("input", "IMAGE_RGB"),
    Stage("paint", "BRUSH_DATA"),
    Stage("poster", "IMAGE_ZDEPTH", closed=True),
    Stage("outline", "MOD_LINEART"),
    Stage("fog", "MOD_FLUIDSIM"),
    Stage("depth", "CAMERA_DATA", closed=True),
    Stage("grade", "COLOR"),
    Stage("ramp", "IPO_EASE_IN_OUT", closed=True),
    Stage("glare", "LIGHT_SUN"),
    Stage("lens", "CON_CAMERASOLVER", closed=True),
    Stage("vignette", "MESH_CIRCLE"),
    Stage("grain", "TEXTURE", closed=True),
    Stage("canvas", "TEXTURE_DATA", closed=True),
    Stage("sharpen", "MOD_SMOOTH", closed=True),
)

STAGE_KEYS = tuple(s.key for s in STAGES)

# --------------------------------------------------------------- menus

KUWAHARA_KINDS = (("Anisotropic", "enum.kuwahara.aniso"),
                  ("Classic", "enum.kuwahara.classic"))

GLARE_KINDS = (("Bloom", "enum.glare.bloom"),
               ("Fog Glow", "enum.glare.fog_glow"),
               ("Streaks", "enum.glare.streaks"),
               ("Ghosts", "enum.glare.ghosts"),
               ("Simple Star", "enum.glare.star"))

GLARE_QUALITY = (("High", "enum.quality.high"),
                 ("Medium", "enum.quality.medium"),
                 ("Low", "enum.quality.low"))

# Source du masque de restriction. L'ordre fixe l'index ecrit dans le noeud
# Value CYM_MaskSource, qui pilote les aiguillages du graphe: ne pas
# reordonner sans reconstruire les etages existants.
MASK_SOURCES = (("NONE", "enum.mask.none"),
                ("CRYPTO_OBJECT", "enum.mask.crypto_object"),
                ("CRYPTO_MATERIAL", "enum.mask.crypto_material"),
                ("INDEX_OBJECT", "enum.mask.index_object"),
                ("INDEX_MATERIAL", "enum.mask.index_material"))

MASK_SOURCE_INDEX = {ident: i for i, (ident, _) in enumerate(MASK_SOURCES)}


def _p(*a, **k):
    return Param(*a, **k)


# ----------------------------------------------------------- la table
# ident = nom du noeud Value, ou du noeud porteur pour les couleurs et les
# menus. Les noms sont stables: un .blend enregistre avec une version
# anterieure retrouve ses reglages tant que l'ident ne bouge pas.

PARAMS = (
    # --- 1. entree: on cale l'image avant tout le reste -------------------
    _p("input", "enabled", "b", True, "CYM_InputOn"),
    _p("input", "exposure", "v", 0.0, "CYM_Exposure", mn=-4.0, mx=4.0,
       soft_mn=-2.0, soft_mx=2.0),
    _p("input", "black", "v", 0.0, "CYM_Black", mn=0.0, mx=0.5, precision=4),
    _p("input", "white", "v", 1.0, "CYM_White", mn=0.3, mx=3.0, soft_mx=2.0),
    _p("input", "gamma", "v", 1.0, "CYM_Gamma", mn=0.1, mx=4.0, soft_mx=2.5),
    _p("input", "temperature", "v", 0.0, "CYM_Temp", mn=-1.0, mx=1.0),
    _p("input", "tint", "v", 0.0, "CYM_TintWB", mn=-1.0, mx=1.0),

    # --- 2. peinture: filtre Kuwahara, coeur du rendu peint ---------------
    _p("paint", "enabled", "b", True, "CYM_PaintOn"),
    _p("paint", "size", "v", 9.0, "CYM_PaintSize", mn=0.0, mx=64.0,
       soft_mx=32.0, precision=1),
    _p("paint", "sharpness", "v", 0.55, "CYM_PaintSharp"),
    _p("paint", "eccentricity", "v", 0.85, "CYM_PaintEcc", mn=0.0, mx=2.0),
    _p("paint", "uniformity", "i", 6.0, "CYM_Paint", target="Uniformity",
       mn=1.0, mx=50.0, precision=0),
    _p("paint", "kind", "e", "Anisotropic", "CYM_Paint", target="Type",
       items=KUWAHARA_KINDS),

    # --- 3. aplats: quantification de la valeur, facon cel ----------------
    _p("poster", "enabled", "b", False, "CYM_PosterOn"),
    _p("poster", "amount", "v", 0.6, "CYM_PosterAmt"),
    _p("poster", "steps", "v", 6.0, "CYM_PosterSteps", mn=2.0, mx=32.0,
       soft_mx=16.0, precision=0),
    _p("poster", "sat_steps", "v", 0.0, "CYM_PosterSat"),

    # --- 4. ligne de contour ----------------------------------------------
    _p("outline", "enabled", "b", False, "CYM_LineOn"),
    _p("outline", "strength", "v", 0.7, "CYM_Line"),
    _p("outline", "thickness", "v", 3.0, "CYM_LineWidth", mn=0.5, mx=20.0,
       soft_mx=10.0, precision=1),
    _p("outline", "threshold_lo", "v", 0.004, "CYM_LineLo", mn=0.0, mx=0.2,
       precision=4),
    _p("outline", "threshold_hi", "v", 0.030, "CYM_LineHi", mn=0.0, mx=0.5,
       precision=4),
    _p("outline", "depth_range", "v", 40.0, "CYM_LineRange", mn=0.5, mx=1000.0,
       soft_mx=200.0, precision=1),
    _p("outline", "normal_amount", "v", 0.5, "CYM_LineNrmAmt"),
    _p("outline", "normal_threshold", "v", 0.25, "CYM_LineNrmThr"),
    _p("outline", "softness", "v", 1.0, "CYM_LineSoft", mn=0.0, mx=8.0,
       precision=1),
    _p("outline", "color", "c", (0.04, 0.09, 0.12, 1.0), "CYM_LineMix"),

    # --- 5. perspective atmospherique -------------------------------------
    _p("fog", "enabled", "b", True, "CYM_FogOn"),
    _p("fog", "strength", "v", 0.35, "CYM_Fog"),
    _p("fog", "power", "v", 1.0, "CYM_FogPow", mn=0.2, mx=4.0),
    _p("fog", "color", "c", (0.16, 0.30, 0.38, 1.0), "CYM_FogMix"),

    # --- 6. flou de profondeur --------------------------------------------
    _p("depth", "enabled", "b", False, "CYM_DepthOn"),
    _p("depth", "amount", "v", 1.0, "CYM_DepthAmt"),
    _p("depth", "focus", "v", 12.0, "CYM_DepthFocus", mn=0.0, mx=1000.0,
       soft_mx=100.0, precision=2, subtype="DISTANCE"),
    _p("depth", "range", "v", 18.0, "CYM_DepthRange", mn=0.1, mx=500.0,
       soft_mx=100.0, precision=2, subtype="DISTANCE"),
    _p("depth", "blur", "v", 12.0, "CYM_DepthBlur", mn=0.0, mx=200.0,
       soft_mx=64.0, precision=1),

    # --- 7. etalonnage: ombres, medium, hautes lumieres -------------------
    _p("grade", "enabled", "b", True, "CYM_GradeOn"),
    _p("grade", "shadow_range", "v", 0.30, "CYM_ShadowRange"),
    _p("grade", "shadow_amount", "v", 1.0, "CYM_ShadowAmt"),
    _p("grade", "mid_amount", "v", 0.0, "CYM_MidAmt"),
    _p("grade", "high_range", "v", 0.48, "CYM_HighRange"),
    _p("grade", "high_amount", "v", 0.35, "CYM_HighAmt"),
    _p("grade", "lift", "v", 0.0, "CYM_Lift", mn=-0.4, mx=0.4, precision=4),
    _p("grade", "gain", "v", 1.0, "CYM_Gain", mn=0.0, mx=3.0, soft_mx=2.0),
    _p("grade", "midtone", "v", 1.0, "CYM_Midtone", mn=0.1, mx=4.0,
       soft_mx=2.5),
    _p("grade", "contrast", "v", 0.32, "CYM_ContrastV", mn=-1.0, mx=2.0),
    _p("grade", "saturation", "v", 1.18, "CYM_SaturationV", mn=0.0, mx=3.0),
    _p("grade", "shadow_tint", "c", (0.62, 0.76, 1.0, 1.0), "CYM_ShadowTint"),
    _p("grade", "mid_tint", "c", (0.72, 0.70, 0.66, 1.0), "CYM_MidTint"),
    _p("grade", "light_tint", "c", (1.0, 0.72, 0.38, 1.0), "CYM_LightTint"),

    # --- 8. remap par rampe: la luminance choisit la couleur --------------
    _p("ramp", "enabled", "b", False, "CYM_RampOn"),
    _p("ramp", "amount", "v", 0.8, "CYM_RampAmt"),
    _p("ramp", "lo", "v", 0.0, "CYM_RampLo"),
    _p("ramp", "hi", "v", 1.0, "CYM_RampHi"),
    _p("ramp", "keep_value", "v", 0.0, "CYM_RampKeep"),

    # --- 9. halo ----------------------------------------------------------
    _p("glare", "enabled", "b", True, "CYM_GlareOn"),
    _p("glare", "strength", "v", 0.35, "CYM_BloomV", mn=0.0, mx=3.0,
       soft_mx=1.5),
    _p("glare", "threshold", "v", 0.75, "CYM_BloomThr", mn=0.0, mx=4.0,
       soft_mx=2.0),
    _p("glare", "size", "v", 0.55, "CYM_BloomSize"),
    _p("glare", "smoothness", "v", 0.30, "CYM_BloomSmooth"),
    _p("glare", "saturation", "v", 1.0, "CYM_BloomSat", mn=0.0, mx=3.0),
    _p("glare", "fade", "v", 0.90, "CYM_BloomFade"),
    _p("glare", "streak_angle", "v", 0.0, "CYM_BloomAngle", mn=-3.15, mx=3.15,
       subtype="ANGLE"),
    _p("glare", "streaks", "i", 4, "CYM_Bloom", target="Streaks", mn=1.0,
       mx=16.0),
    _p("glare", "iterations", "i", 3, "CYM_Bloom", target="Iterations",
       mn=2.0, mx=5.0),
    _p("glare", "tint", "k", (1.0, 1.0, 1.0, 1.0), "CYM_Bloom", target="Tint"),
    _p("glare", "kind", "e", "Bloom", "CYM_Bloom", target="Type",
       items=GLARE_KINDS),
    _p("glare", "quality", "e", "High", "CYM_Bloom", target="Quality",
       items=GLARE_QUALITY),

    # --- 9. optique -------------------------------------------------------
    _p("lens", "enabled", "b", False, "CYM_LensOn"),
    _p("lens", "dispersion", "v", 0.015, "CYM_Dispersion", mn=0.0, mx=0.3,
       soft_mx=0.1, precision=4),
    _p("lens", "distortion", "v", 0.0, "CYM_Distort", mn=-0.5, mx=0.5,
       soft_mn=-0.2, soft_mx=0.2, precision=4),

    # --- 10. vignettage ---------------------------------------------------
    _p("vignette", "enabled", "b", True, "CYM_VignetteOn"),
    _p("vignette", "amount", "v", 0.45, "CYM_VignetteV"),
    _p("vignette", "size", "v", 0.65, "CYM_VignetteSize", mn=0.05, mx=1.5),
    _p("vignette", "roundness", "v", 0.5, "CYM_VignetteRound"),
    _p("vignette", "softness", "v", 180.0, "CYM_VignetteSoft", mn=0.0,
       mx=600.0, soft_mx=400.0, precision=0),
    _p("vignette", "color", "c", (0.0, 0.0, 0.0, 1.0), "CYM_VignetteTint"),

    # --- 11. grain --------------------------------------------------------
    _p("grain", "enabled", "b", False, "CYM_GrainOn"),
    _p("grain", "amount", "v", 0.12, "CYM_GrainAmt", mn=0.0, mx=1.0,
       soft_mx=0.5),
    _p("grain", "size", "v", 1.0, "CYM_GrainSize", mn=0.05, mx=8.0),
    _p("grain", "chroma", "v", 0.0, "CYM_GrainChroma"),
    _p("grain", "animate", "s", False),

    # --- 12. toile --------------------------------------------------------
    _p("canvas", "enabled", "b", False, "CYM_CanvasOn"),
    _p("canvas", "amount", "v", 0.25, "CYM_CanvasAmt"),
    _p("canvas", "size", "v", 1.4, "CYM_CanvasSize", mn=0.05, mx=8.0),

    # --- 13. nettete ------------------------------------------------------
    _p("sharpen", "enabled", "b", False, "CYM_SharpOn"),
    _p("sharpen", "amount", "v", 0.35, "CYM_SharpAmt", mn=0.0, mx=3.0,
       soft_mx=1.5),
    _p("sharpen", "radius", "v", 2.0, "CYM_SharpRadius", mn=0.5, mx=20.0,
       soft_mx=8.0, precision=1),
)


# Restriction par masque, un interrupteur par etage. Genere plutot qu'ecrit
# treize fois: le libelle et l'infobulle sont les memes partout, seul
# l'identifiant du noeud change. Place en fin de table, donc en fin de
# chaque etage, mais le panneau le remonte en tete parce qu'il decide de
# tous les autres.
MASK_PARAMS = tuple(
    _p(s.key, "masked", "b", False, "CYM_Masked_" + s.key,
       key="prop.stage.masked")
    for s in STAGES)

PARAMS = PARAMS + MASK_PARAMS


# ------------------------------------------------------------------- ciel
# Le ciel n'est pas un etage de l'image: il est construit dans le monde, et
# les valeurs sont ecrites dans le node tree du monde et non dans celui du
# compositeur. La table a la meme forme, seul le destinataire change.

SKY_SECTIONS = (
    Stage("base", "WORLD"),
    Stage("celestial", "LIGHT_SUN"),
    Stage("sun", "LIGHT_POINT"),
    Stage("moon", "SHADING_RENDERED", closed=True),
    Stage("stars", "OUTLINER_OB_LIGHTPROBE", closed=True),
    Stage("clouds", "MOD_OCEAN", closed=True),
    Stage("ground", "MESH_PLANE", closed=True),
    Stage("lamp", "OUTLINER_DATA_LIGHT"),
)

SKY_SECTION_KEYS = tuple(s.key for s in SKY_SECTIONS)

SKY_MODES = (("GRADIENT", "enum.sky.gradient"),
             ("PHYSICAL", "enum.sky.physical"))


def _s(*a, **k):
    """Reglage de ciel. Meme forme qu'un reglage d'etage."""
    return Param(*a, **k)


SKY_PARAMS = (
    # --- fond ------------------------------------------------------------
    _s("base", "mode", "e", "GRADIENT", "CYM_Sky_ModeNode", target="",
       items=SKY_MODES),
    _s("base", "strength", "v", 1.0, "CYM_Sky_Strength", mn=0.0, mx=20.0,
       soft_mx=5.0),
    _s("base", "zenith", "c", (0.09, 0.20, 0.44, 1.0), "CYM_Sky_Zenith"),
    _s("base", "horizon", "c", (0.55, 0.62, 0.74, 1.0), "CYM_Sky_Horizon"),
    _s("base", "ground", "c", (0.16, 0.13, 0.11, 1.0), "CYM_Sky_Ground"),
    _s("base", "horizon_height", "v", 0.0, "CYM_Sky_HorizonH", mn=-1.0,
       mx=1.0),
    _s("base", "horizon_blur", "v", 0.35, "CYM_Sky_HorizonB", mn=0.01,
       mx=2.0, soft_mx=1.0),
    _s("base", "haze", "v", 0.30, "CYM_Sky_Haze"),

    # --- direction du corps celeste --------------------------------------
    _s("celestial", "elevation", "v", 0.28, "CYM_Sky_Elev", mn=-1.5708,
       mx=1.5708, subtype="ANGLE"),
    _s("celestial", "azimuth", "v", 0.80, "CYM_Sky_Azim", mn=-6.2832,
       mx=6.2832, subtype="ANGLE"),

    # --- soleil ------------------------------------------------------------
    _s("sun", "enabled", "b", True, "CYM_Sky_SunOn"),
    _s("sun", "size", "v", 2.0, "CYM_Sky_SunSize", mn=0.05, mx=45.0,
       soft_mx=20.0, precision=2),
    _s("sun", "color", "c", (1.0, 0.86, 0.62, 1.0), "CYM_Sky_SunColor"),
    _s("sun", "intensity", "v", 12.0, "CYM_Sky_SunInt", mn=0.0, mx=200.0,
       soft_mx=50.0, precision=1),
    _s("sun", "glow", "v", 0.35, "CYM_Sky_SunGlow"),
    _s("sun", "glow_size", "v", 40.0, "CYM_Sky_SunGlowSize", mn=1.0,
       mx=400.0, soft_mx=150.0, precision=0),

    # --- lune ---------------------------------------------------------------
    _s("moon", "enabled", "b", False, "CYM_Sky_MoonOn"),
    _s("moon", "elevation", "v", 0.62, "CYM_Sky_MoonElev", mn=-1.5708,
       mx=1.5708, subtype="ANGLE"),
    _s("moon", "azimuth", "v", -1.20, "CYM_Sky_MoonAzim", mn=-6.2832,
       mx=6.2832, subtype="ANGLE"),
    _s("moon", "size", "v", 3.0, "CYM_Sky_MoonSize", mn=0.05, mx=45.0,
       soft_mx=20.0, precision=2),
    _s("moon", "color", "c", (0.86, 0.90, 1.0, 1.0), "CYM_Sky_MoonColor"),
    _s("moon", "intensity", "v", 4.0, "CYM_Sky_MoonInt", mn=0.0, mx=50.0,
       soft_mx=20.0, precision=1),
    _s("moon", "phase", "v", 0.35, "CYM_Sky_MoonPhase", mn=-1.0, mx=1.0),
    _s("moon", "glow", "v", 0.30, "CYM_Sky_MoonGlow"),

    # --- etoiles -------------------------------------------------------------
    _s("stars", "enabled", "b", False, "CYM_Sky_StarsOn"),
    _s("stars", "density", "v", 260.0, "CYM_Sky_StarsDens", mn=10.0,
       mx=2000.0, soft_mx=800.0, precision=0),
    _s("stars", "size", "v", 0.30, "CYM_Sky_StarsSize"),
    _s("stars", "intensity", "v", 3.0, "CYM_Sky_StarsInt", mn=0.0, mx=40.0,
       soft_mx=15.0, precision=1),
    _s("stars", "color", "c", (0.86, 0.92, 1.0, 1.0), "CYM_Sky_StarsColor"),
    _s("stars", "horizon_fade", "v", 0.45, "CYM_Sky_StarsFade"),
    _s("stars", "milkyway", "v", 0.0, "CYM_Sky_MilkyWay"),

    # --- nuages ---------------------------------------------------------------
    _s("clouds", "enabled", "b", False, "CYM_Sky_CloudsOn"),
    _s("clouds", "amount", "v", 0.45, "CYM_Sky_CloudsAmt"),
    _s("clouds", "scale", "v", 3.0, "CYM_Sky_CloudsScale", mn=0.2, mx=40.0,
       soft_mx=12.0, precision=2),
    _s("clouds", "detail", "v", 5.0, "CYM_Sky_CloudsDetail", mn=0.0, mx=15.0),
    _s("clouds", "color", "c", (0.92, 0.90, 0.88, 1.0), "CYM_Sky_CloudsColor"),
    _s("clouds", "height", "v", 0.25, "CYM_Sky_CloudsHeight", mn=-1.0,
       mx=1.0),
    _s("clouds", "softness", "v", 0.35, "CYM_Sky_CloudsSoft", mn=0.01,
       mx=1.0),

    # --- projection au sol -----------------------------------------------------
    # Ces deux reglages vivent sur le materiau de projection et non dans le
    # groupe: ils decrivent ou est pose l'observateur, pas le ciel.
    _s("ground", "height", "v", 1.60, mn=0.0, mx=200.0, soft_mx=20.0,
       precision=2, subtype="DISTANCE"),
    _s("ground", "scale", "v", 1.0, mn=0.02, mx=20.0, soft_mx=5.0,
       precision=3),

    # --- lampe assortie --------------------------------------------------------
    _s("lamp", "enabled", "b", True, key="prop.lamp.enabled"),
    _s("lamp", "energy", "v", 3.0, mn=0.0, mx=100.0, soft_mx=20.0,
       precision=2),
    _s("lamp", "angle", "v", 0.035, mn=0.0, mx=0.6, precision=4),
    _s("lamp", "follow_moon", "b", False),
)

SKY_BY_SECTION = {}
for _param in SKY_PARAMS:
    SKY_BY_SECTION.setdefault(_param.stage, []).append(_param)
del _param

SKY_BY_PATH = {p.path: p for p in SKY_PARAMS}

# La lampe n'est pas dans le graphe du monde: elle est posee sur un objet.
SKY_GRAPH_PARAMS = tuple(p for p in SKY_PARAMS
                         if p.stage not in ("lamp", "ground"))


def sky_defaults():
    return {p.path: p.default for p in SKY_PARAMS}


def sky_params(section, kinds=None):
    out = SKY_BY_SECTION.get(section, ())
    if kinds is None:
        return list(out)
    return [p for p in out if p.kind in kinds]


# ------------------------------------------------------------------ index

BY_STAGE = {}
for _param in PARAMS:
    BY_STAGE.setdefault(_param.stage, []).append(_param)
del _param

BY_PATH = {p.path: p for p in PARAMS}

VALUE_PARAMS = tuple(p for p in PARAMS if p.kind in ("v", "b"))
COLOR_PARAMS = tuple(p for p in PARAMS if p.kind == "c")
SOCKET_COLOR_PARAMS = tuple(p for p in PARAMS if p.kind == "k")
DIRECT_PARAMS = tuple(p for p in PARAMS if p.kind in ("i", "e"))


def defaults():
    """Valeurs par defaut de tous les reglages, indexees par chemin."""
    return {p.path: p.default for p in PARAMS}


def stage_params(stage, kinds=None):
    """Reglages d'un etage, dans l'ordre de la table."""
    out = BY_STAGE.get(stage, ())
    if kinds is None:
        return list(out)
    return [p for p in out if p.kind in kinds]
