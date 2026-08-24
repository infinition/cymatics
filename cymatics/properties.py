# -*- coding: utf-8 -*-
"""Proprietes de scene, fabriquees depuis la table de params.py.

Aucune propriete de compositing n'est ecrite a la main ici. Chaque ligne de
PARAMS produit une propriete, son infobulle et son rappel de mise a jour.
Le rappel ecrit directement dans le noeud correspondant du groupe, donc
bouger un curseur change l'image sans reconstruire le graphe.

Les groupes sont un par etage, accessibles par settings.stage("fog"). Cette
indirection evite d'avoir quatre vingts proprietes a plat sur la scene, et
laisse les panneaux se dessiner par simple parcours de la table.
"""

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, PointerProperty,
                       StringProperty)
from bpy.types import PropertyGroup

from . import camera, engines, grade, params as P, shader, sky
from .i18n import available, clear_cache, tt

# Prefixes des pointeurs de sous groupes sur le groupe principal.
STAGE_ATTR = "s_"
SKY_ATTR = "sky_"


def stage_attr(key):
    return STAGE_ATTR + key


# ------------------------------------------------------------- infobulles

def _label(key):
    return tt(key)


def _desc(key):
    """Infobulle d'un reglage, avec repli sur son libelle.

    Une cle .desc absente vaut mieux qu'une infobulle affichant le nom de la
    cle: on retombe sur le libelle, qui est toujours defini.
    """
    dk = key + ".desc"
    value = tt(dk)
    return value if value != dk else tt(key)


# ------------------------------------------------------ rappels de mise a jour

def _push(path, value):
    try:
        grade.set_control(path, value)
    except (KeyError, RuntimeError, AttributeError):
        # L'etage n'est pas encore construit: la valeur sera poussee par
        # push_all a la prochaine construction.
        pass


def _push_sky(path, value):
    try:
        sky.set_sky(path, value)
    except (KeyError, RuntimeError, AttributeError):
        # Le monde n'est pas encore construit: la valeur partira au premier
        # build_sky, comme pour l'etage image.
        pass


def _update_param(param, pusher=None):
    """Rappel de mise a jour: une propriete, une ecriture dans le graphe."""
    prop = param.prop
    path = param.path
    write = pusher or _push

    def _fn(self, context):
        write(path, getattr(self, prop))
    return _fn


def _update_grain_animation(self, context):
    grade.set_grain_animation(bool(self.animate))


_SPECIAL_UPDATES = {
    "grain.animate": _update_grain_animation,
}


# --------------------------------------------------- fabrique de proprietes

def _make_property(param, pusher=None):
    key = param.key
    name = _label(key)
    desc = _desc(key)
    update = (_SPECIAL_UPDATES.get(param.path)
              or _update_param(param, pusher))

    if param.kind == "b" or (param.kind == "s"
                             and isinstance(param.default, bool)):
        return BoolProperty(name=name, description=desc,
                            default=bool(param.default), update=update)

    if param.kind == "v":
        return FloatProperty(
            name=name, description=desc, default=float(param.default),
            min=param.mn, max=param.mx, soft_min=param.soft_mn,
            soft_max=param.soft_mx, precision=param.precision,
            subtype=param.subtype, update=update)

    if param.kind == "i":
        return IntProperty(
            name=name, description=desc, default=int(param.default),
            min=int(param.mn), max=int(param.mx), update=update)

    if param.kind in ("c", "k"):
        return FloatVectorProperty(
            name=name, description=desc, subtype="COLOR", size=4,
            min=0.0, max=1.0, default=tuple(param.default), update=update)

    if param.kind == "e":
        items = [(ident, tt(k), _desc(k)) for ident, k in param.items]
        return EnumProperty(name=name, description=desc, items=items,
                            default=param.default, update=update)

    return None


def _make_group_class(prefix, key, params, pusher=None):
    """Fabrique un PropertyGroup depuis une portion de table.

    Le meme moule sert aux etages de l'image et aux sections du ciel. Seul
    le destinataire de l'ecriture change, d'ou le pusher.
    """
    annotations = {}
    for param in params:
        prop = _make_property(param, pusher)
        if prop is not None:
            annotations[param.prop] = prop
    namespace = {
        "__annotations__": annotations,
        "__doc__": "Reglages: %s %s." % (prefix, key),
        "stage_key": key,
    }
    return type("CYM_%s_%s" % (prefix, key.title()), (PropertyGroup,),
                namespace)


STAGE_CLASSES = tuple(
    _make_group_class("Stage", s.key, P.stage_params(s.key))
    for s in P.STAGES)

SKY_CLASSES = tuple(
    _make_group_class("Sky", s.key, P.sky_params(s.key), _push_sky)
    for s in P.SKY_SECTIONS)


# ------------------------------------------------------------ enumerations

def _palette_items(self, context):
    # Les cles de preset sont des identifiants techniques, pas des libelles:
    # on les met en forme plutot que de les traduire, un nom de look est un
    # nom propre.
    return [(k, k.replace("_", " ").title(), "") for k in shader.PRESETS]


def _surface_items(self, context):
    return [(k, k.replace("_", " ").title(), "") for k in shader.SURFACES]


def _look_items(self, context):
    return [(k, k.replace("_", " ").title(), "") for k in grade.GRADES]


def _sky_items(self, context):
    return [(k, k.replace("_", " ").title(), "") for k in sky.SKIES]


def _engine_items(self, context):
    return [(k, k.replace("_", " ").title(), "")
            for k in engines.ENGINE_KEYS if engines.is_available(k)]


def _camera_items(self, context):
    return [(k, k.replace("_", " ").title(), "") for k in camera.CAMERA_KEYS]


def _update_sky_preset(self, context):
    apply_sky(context.scene, self.sky_preset)


def _language_items(self, context):
    items = [("auto", tt("lang.auto"), "")]
    items += [(code, code.upper(), "") for code in available()]
    return items


def _tap_items(self, context):
    from .i18n import t
    items = [("", t("debug.final"), "")]
    for name in grade.taps():
        key = name.replace(grade.TAP_PREFIX, "")
        label = t("stage." + key) if key in P.STAGE_KEYS else name
        items.append((name, label, ""))
    return items


# ----------------------------------------------------------- mises a jour

def _update_mist(self, context):
    grade.set_mist_range(self.mist_start, self.mist_depth)


def _update_attached(self, context):
    nt = grade.tree()
    context.scene.use_nodes = True
    context.scene.compositing_node_group = nt if self.attached else None


def _update_language(self, context):
    clear_cache()
    for area in getattr(context.screen, "areas", ()):
        area.tag_redraw()


def _update_look(self, context):
    if self.auto_look:
        apply_look(context.scene, self.look)


def _update_tap(self, context):
    grade.set_output(self.debug_tap or None)


def _update_viewport(self, context):
    """Applique l'apercu a toutes les vues 3D ouvertes.

    Le reglage appartient a l'espace de la vue et non a la scene: il faut
    donc le poser sur chaque vue, sinon seule celle sous le curseur change.
    """
    mode = self.viewport_preview
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type != "VIEW_3D":
                continue
            for space in area.spaces:
                if space.type != "VIEW_3D":
                    continue
                try:
                    space.shading.use_compositor = mode
                except (AttributeError, TypeError):
                    continue
            area.tag_redraw()


def _update_relative_sizes(self, context):
    grade.set_global("CYM_RelativeSizes", self.relative_sizes)


def _update_mask(self, context):
    grade.set_global("CYM_MaskSource",
                     P.MASK_SOURCE_INDEX.get(self.mask_source, 0))
    grade.set_global("CYM_MaskIndex", self.mask_index)
    grade.set_global("CYM_MaskInvert", self.mask_invert)
    grade.set_global("CYM_MaskBlur", self.mask_blur)
    grade.set_mask_id(self.mask_id)


def _mask_source_items(self, context):
    return [(ident, tt(key), _desc(key)) for ident, key in P.MASK_SOURCES]


# ------------------------------------------------------------- groupe racine

class CAConceptSettings(PropertyGroup):
    """Reglages de la scene. Les etages vivent dans des sous groupes."""

    language: EnumProperty(
        name=tt("prop.language"), description=_desc("prop.language"),
        items=_language_items, update=_update_language)

    show_help: BoolProperty(
        name=tt("prop.show_help"), description=_desc("prop.show_help"),
        default=True)

    # -- shader -----------------------------------------------------------
    palette: EnumProperty(
        name=tt("prop.palette"), description=_desc("prop.palette"),
        items=_palette_items)
    surface: EnumProperty(
        name=tt("prop.surface"), description=_desc("prop.surface"),
        items=_surface_items)
    light_gain: FloatProperty(
        name=tt("prop.light_gain"), description=_desc("prop.light_gain"),
        default=9.0, min=0.02, max=20.0)
    apply_to: EnumProperty(
        name=tt("prop.apply_to"), description=_desc("prop.apply_to"),
        items=[("SELECTED", tt("enum.scope.selected"),
                _desc("enum.scope.selected")),
               ("VISIBLE", tt("enum.scope.visible"),
                _desc("enum.scope.visible")),
               ("ALL", tt("enum.scope.all"), _desc("enum.scope.all"))],
        default="SELECTED")

    # -- compositing global -----------------------------------------------
    look: EnumProperty(
        name=tt("prop.look"), description=_desc("prop.look"),
        items=_look_items, update=_update_look)
    auto_look: BoolProperty(
        name=tt("prop.auto_look"), description=_desc("prop.auto_look"),
        default=True)
    attached: BoolProperty(
        name=tt("prop.attached"), description=_desc("prop.attached"),
        default=True, update=_update_attached)
    skip_disabled: BoolProperty(
        name=tt("prop.skip_disabled"), description=_desc("prop.skip_disabled"),
        default=False)
    debug_tap: EnumProperty(
        name=tt("prop.debug_tap"), description=_desc("prop.debug_tap"),
        items=_tap_items, update=_update_tap)

    mist_start: FloatProperty(
        name=tt("prop.mist_start"), description=_desc("prop.mist_start"),
        default=9.0, min=0.0, subtype="DISTANCE", update=_update_mist)
    mist_depth: FloatProperty(
        name=tt("prop.mist_depth"), description=_desc("prop.mist_depth"),
        default=30.0, min=0.1, subtype="DISTANCE", update=_update_mist)

    engine: EnumProperty(
        name=tt("prop.engine"), description=_desc("prop.engine"),
        items=_engine_items)

    camera_preset: EnumProperty(
        name=tt("prop.camera_preset"), description=_desc("prop.camera_preset"),
        items=_camera_items, default=None)

    frame_margin: FloatProperty(
        name=tt("prop.frame_margin"), description=_desc("prop.frame_margin"),
        default=1.25, min=1.0, max=4.0, soft_max=2.0)

    sky_preset: EnumProperty(
        name=tt("prop.sky_preset"), description=_desc("prop.sky_preset"),
        items=_sky_items, update=_update_sky_preset)

    preset_path: StringProperty(
        name=tt("prop.preset_path"), description=_desc("prop.preset_path"),
        subtype="FILE_PATH", default="")

    # -- apercu dans la vue 3D --------------------------------------------
    viewport_preview: EnumProperty(
        name=tt("prop.viewport_preview"),
        description=_desc("prop.viewport_preview"),
        items=[("DISABLED", tt("enum.viewport.disabled"),
                _desc("enum.viewport.disabled")),
               ("CAMERA", tt("enum.viewport.camera"),
                _desc("enum.viewport.camera")),
               ("ALWAYS", tt("enum.viewport.always"),
                _desc("enum.viewport.always"))],
        default="DISABLED", update=_update_viewport)

    # -- tailles relatives a la resolution --------------------------------
    relative_sizes: BoolProperty(
        name=tt("prop.relative_sizes"),
        description=_desc("prop.relative_sizes"),
        default=False, update=_update_relative_sizes)

    # -- masque de restriction --------------------------------------------
    mask_source: EnumProperty(
        name=tt("prop.mask_source"), description=_desc("prop.mask_source"),
        items=_mask_source_items, update=_update_mask)
    mask_id: StringProperty(
        name=tt("prop.mask_id"), description=_desc("prop.mask_id"),
        default="", update=_update_mask)
    mask_index: IntProperty(
        name=tt("prop.mask_index"), description=_desc("prop.mask_index"),
        default=1, min=0, max=32767, update=_update_mask)
    mask_invert: BoolProperty(
        name=tt("prop.mask_invert"), description=_desc("prop.mask_invert"),
        default=False, update=_update_mask)
    mask_blur: FloatProperty(
        name=tt("prop.mask_blur"), description=_desc("prop.mask_blur"),
        default=2.0, min=0.0, max=64.0, soft_max=16.0,
        update=_update_mask)

    def stage(self, key):
        """Sous groupe d'un etage de l'image, par sa cle."""
        return getattr(self, stage_attr(key), None)

    def sky(self, key):
        """Sous groupe d'une section de ciel, par sa cle."""
        return getattr(self, SKY_ATTR + key, None)


# Les pointeurs d'etage sont ajoutes apres coup: le nom de chaque sous
# groupe depend de la table, on ne peut pas les ecrire dans le corps de la
# classe sans les dupliquer.
CAConceptSettings.__annotations__.update({
    stage_attr(s.key): PointerProperty(type=cls)
    for s, cls in zip(P.STAGES, STAGE_CLASSES)
})
CAConceptSettings.__annotations__.update({
    SKY_ATTR + s.key: PointerProperty(type=cls)
    for s, cls in zip(P.SKY_SECTIONS, SKY_CLASSES)
})


# --------------------------------------------------------- synchronisation

def collect(scene):
    """Valeurs courantes de tous les reglages, indexees par chemin.

    Les reglages globaux sont indexes par l'identifiant de leur noeud, pas
    par un chemin d'etage: ils n'appartiennent a aucun etage.
    """
    st = scene.cym_settings
    out = {}
    for param in P.PARAMS:
        group = st.stage(param.stage)
        if group is None:
            continue
        value = getattr(group, param.prop, None)
        if value is None:
            continue
        out[param.path] = (tuple(value) if param.kind in ("c", "k")
                           else value)
    out.update({
        "CYM_RelativeSizes": 1.0 if st.relative_sizes else 0.0,
        "CYM_MaskSource": float(P.MASK_SOURCE_INDEX.get(st.mask_source, 0)),
        "CYM_MaskIndex": float(st.mask_index),
        "CYM_MaskInvert": 1.0 if st.mask_invert else 0.0,
        "CYM_MaskBlur": float(st.mask_blur),
        "mask_id": st.mask_id,
    })
    return out


def push_all(scene):
    """Pousse toutes les valeurs vers le graphe, apres reconstruction."""
    st = scene.cym_settings
    for path, value in collect(scene).items():
        if path in P.BY_PATH:
            _push(path, value)
    _update_relative_sizes(st, None)
    _update_mask(st, None)
    grain = st.stage("grain")
    if grain is not None:
        grade.set_grain_animation(bool(grain.animate))


def sync_from_grade(scene):
    """Aligne les proprietes sur l'etat reel du graphe.

    Sert apres l'ouverture d'un fichier ou apres une modification faite a la
    main dans l'espace Compositing: le panneau doit montrer ce que le graphe
    contient, pas ce qu'il contenait.
    """
    st = scene.cym_settings
    current = grade.get_controls()
    if not current:
        return 0
    count = 0
    for path, value in current.items():
        param = P.BY_PATH.get(path)
        group = st.stage(param.stage) if param else None
        if group is None:
            continue
        try:
            if param.kind == "b":
                group[param.prop] = bool(value >= 0.5)
            elif param.kind in ("c", "k"):
                group[param.prop] = tuple(value)
            elif param.kind == "i":
                group[param.prop] = int(round(float(value)))
            elif param.kind == "e":
                setattr(group, param.prop, value)
            else:
                group[param.prop] = float(value)
            count += 1
        except (TypeError, ValueError, KeyError):
            continue
    return count


def apply_look(scene, name):
    """Recopie un look dans les proprietes, qui le propagent au graphe."""
    look = grade.GRADES.get(name)
    if not look:
        return []
    st = scene.cym_settings
    done = []
    for path, value in look.items():
        param = P.BY_PATH.get(path)
        group = st.stage(param.stage) if param else None
        if group is None:
            continue
        try:
            setattr(group, param.prop, value)
            done.append(path)
        except (TypeError, ValueError):
            continue
    return done


def collect_sky(scene):
    """Valeurs courantes du ciel, indexees par chemin."""
    st = scene.cym_settings
    out = {}
    for param in P.SKY_PARAMS:
        group = st.sky(param.stage)
        if group is None:
            continue
        value = getattr(group, param.prop, None)
        if value is None:
            continue
        out[param.path] = (tuple(value) if param.kind in ("c", "k")
                           else value)
    return out


def push_sky_all(scene):
    """Pousse tous les reglages de ciel vers le monde."""
    values = collect_sky(scene)
    for path, value in values.items():
        _push_sky(path, value)
    sky.sync_sun_lamp(values)
    return values


def sync_from_sky(scene):
    """Aligne les proprietes sur l'etat reel du monde."""
    st = scene.cym_settings
    current = sky.get_skies()
    count = 0
    for path, value in current.items():
        param = P.SKY_BY_PATH.get(path)
        group = st.sky(param.stage) if param else None
        if group is None:
            continue
        try:
            if param.kind == "b":
                group[param.prop] = bool(value >= 0.5)
            elif param.kind == "c":
                group[param.prop] = tuple(value)
            else:
                group[param.prop] = float(value)
            count += 1
        except (TypeError, ValueError, KeyError):
            continue
    return count


def apply_sky(scene, name):
    """Recopie un ciel dans les proprietes, qui le propagent au monde."""
    preset = sky.SKIES.get(name)
    if not preset:
        return []
    st = scene.cym_settings
    done = []
    for path, value in preset.items():
        param = P.SKY_BY_PATH.get(path)
        group = st.sky(param.stage) if param else None
        if group is None:
            continue
        try:
            setattr(group, param.prop, value)
            done.append(path)
        except (TypeError, ValueError):
            continue
    sky.sync_sun_lamp(collect_sky(scene))
    return done


def reset_stage(scene, key):
    """Remet un etage a ses valeurs par defaut."""
    st = scene.cym_settings
    group = st.stage(key)
    if group is None:
        return 0
    count = 0
    for param in P.stage_params(key):
        try:
            setattr(group, param.prop, param.default)
            count += 1
        except (TypeError, ValueError):
            continue
    return count


# ------------------------------------------------------------ enregistrement

CLASSES = STAGE_CLASSES + SKY_CLASSES + (CAConceptSettings,)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.cym_settings = PointerProperty(type=CAConceptSettings)


def unregister():
    if hasattr(bpy.types.Scene, "cym_settings"):
        del bpy.types.Scene.cym_settings
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
