# -*- coding: utf-8 -*-
"""Panneaux de la barre laterale N, onglet Cymatics.

Le panneau de l'etage image n'est pas ecrit a la main: un sous panneau est
fabrique par etage a partir de la table de params.py, dans l'ordre de
traversee de l'image. Ce qu'on lit de haut en bas dans la barre laterale est
donc exactement ce que l'image traverse.

Chaque sous panneau porte son interrupteur dans son en tete, un bouton solo
et un bouton de remise a zero. Le solo est ce qui rend un reglage
comprehensible: seul l'etage ecoute est actif, sa contribution devient
lisible.
"""

import bpy
from bpy.types import Panel

from . import camera, grade, params as P, shader, sky
from .i18n import t

CATEGORY = "Cymatics"

# Entrees du node group shader, regroupees par panneau. L'ordre est celui de
# la lecture: ce qui porte l'identite d'abord, les details ensuite.
SOCKET_GROUPS = (
    ("group.base", ("Base Color", "Roughness", "Alpha")),
    ("group.light", ("Light Tint", "Shadow Tint", "Light Gain",
                     "Light Balance", "Shadow Depth", "Hue Split",
                     "Terminator Width", "Band Sharpness", "Core Light",
                     "Light Wrap")),
    ("group.ambient", ("Sky Tint", "Bounce Color", "Ambient Strength")),
    ("group.edges", ("Rim Color", "Rim Strength", "Rim Width",
                     "Rim Backlight", "Spec Color", "Spec Strength",
                     "Spec Sharpness")),
    ("group.paint", ("Paint Amount", "Paint Scale", "Stroke Stretch",
                     "Edge Wobble", "Hatch Amount", "Hatch Scale",
                     "Hatch Angle")),
    ("group.details", ("Cavity Tint", "Cavity Strength", "Cavity Distance",
                       "Paint Breakup", "Breakup Scale")),
    ("group.emission", ("Emission Color", "Emission Strength")),
)


def _socket_label(name):
    """Libelle traduit d'un socket, avec repli sur son nom anglais."""
    key = "sock." + name.lower().replace(" ", "_")
    label = t(key)
    return name if label == key else label


def _active_group_node(context):
    obj = context.active_object
    if obj is None:
        return None
    mat = obj.active_material
    if mat is None or not mat.use_nodes:
        return None
    return shader._group_node_of(mat)


def _help(layout, settings, key):
    """Encart explicatif, masquable d'un seul interrupteur global."""
    if not settings.show_help:
        return
    text = t(key)
    if text == key:
        return
    box = layout.box()
    col = box.column(align=True)
    col.scale_y = 0.8
    for i, line in enumerate(text.split("\n")):
        col.label(text=line, icon="INFO" if i == 0 else "BLANK1")


class CymaticsPanel:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY


# ------------------------------------------------------------ mise en place

class CYM_PT_main(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_main"
    bl_label = " "

    def draw_header(self, context):
        self.layout.label(text=t("panel.setup"), icon="SHADERFX")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings

        col = layout.column()
        col.scale_y = 1.7
        col.operator("cym.oneclick", text=t("op.oneclick"), icon="SHADERFX")
        _help(layout, st, "help.oneclick")

        box = layout.box()
        box.label(text=t("group.look"), icon="COLOR")
        col = box.column(align=True)
        col.prop(st, "look", text=t("prop.look"))
        col.prop(st, "palette", text=t("prop.palette"))
        col.prop(st, "surface", text=t("prop.surface"))
        col.prop(st, "light_gain", text=t("prop.light_gain"))
        _help(box, st, "help.light_gain")

        box = layout.box()
        box.label(text=t("group.actions"), icon="MATERIAL")
        box.prop(st, "apply_to", text=t("prop.apply_to"))
        col = box.column(align=True)
        col.operator("cym.install", text=t("op.install"), icon="NODETREE")
        col.operator("cym.apply", text=t("op.apply"), icon="MATERIAL")
        col.operator("cym.repropagate", text=t("op.repropagate"),
                     icon="FILE_REFRESH")
        row = col.row(align=True)
        row.operator("cym.restore", text=t("op.restore"), icon="LOOP_BACK")
        row.operator("cym.restore", text=t("op.restore_all"),
                     icon="TRASH").everything = True

        box = layout.box()
        box.label(text=t("group.engine"), icon="GHOST_ENABLED")
        col = box.column(align=True)
        col.prop(st, "engine", text="")
        col.scale_y = 1.3
        col.operator("cym.engine_apply", text=t("op.engine_apply"),
                     icon="GHOST_ENABLED")
        _help(box, st, "help.engine")

        row = layout.row(align=True)
        row.prop(st, "language", text="")
        row.prop(st, "show_help", text="", icon="QUESTION", toggle=True)


class CYM_PT_surface(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_surface"
    bl_label = " "
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.label(text=t("panel.surface"), icon="MATSPHERE")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        node = _active_group_node(context)
        if node is None:
            layout.label(text=t("msg.no_material"), icon="ERROR")
            _help(layout, st, "help.no_material")
            return

        obj = context.active_object
        layout.label(text="%s / %s" % (obj.name, obj.active_material.name),
                     icon="MATERIAL")
        _help(layout, st, "help.surface")

        for key, names in SOCKET_GROUPS:
            sockets = [node.inputs.get(n) for n in names]
            sockets = [s for s in sockets if s is not None and not s.is_linked]
            if not sockets:
                # Tout est branche sur des textures: afficher des curseurs
                # inertes ferait croire qu'ils sont reglables.
                continue
            box = layout.box()
            box.label(text=t(key))
            col = box.column(align=True)
            for sock in sockets:
                col.prop(sock, "default_value", text=_socket_label(sock.name))


# --------------------------------------------------------------- etage image

class CYM_PT_grade(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_grade"
    bl_label = " "

    def draw_header(self, context):
        self.layout.label(text=t("panel.grade"), icon="NODE_COMPOSITING")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        built = grade.tree() is not None

        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("cym.grade_build",
                     text=t("op.grade_rebuild") if built
                     else t("op.grade_build"),
                     icon="NODE_COMPOSITING")
        if built:
            row.operator("cym.grade_delete", text="", icon="TRASH")

        if not built:
            _help(layout, st, "help.grade_missing")
            return

        row = layout.row(align=True)
        row.prop(st, "attached", text=t("prop.attached"), toggle=True,
                 icon="CHECKBOX_HLT" if st.attached else "CHECKBOX_DEHLT")
        row.operator("cym.grade_sync", text="", icon="FILE_REFRESH")

        row = layout.row(align=True)
        row.operator("cym.stages_all", text=t("op.stages_on"),
                     icon="CHECKBOX_HLT").enable = True
        row.operator("cym.stages_all", text=t("op.stages_off"),
                     icon="CHECKBOX_DEHLT").enable = False

        box = layout.box()
        box.label(text=t("group.preview"), icon="SHADING_RENDERED")
        box.prop(st, "viewport_preview", text="")
        box.prop(st, "relative_sizes", text=t("prop.relative_sizes"))
        _help(box, st, "help.viewport")

        box = layout.box()
        box.label(text=t("group.mask"), icon="MOD_MASK")
        col = box.column(align=True)
        col.prop(st, "mask_source", text="")
        if st.mask_source in ("CRYPTO_OBJECT", "CRYPTO_MATERIAL"):
            col.prop(st, "mask_id", text="")
        elif st.mask_source != "NONE":
            col.prop(st, "mask_index", text=t("prop.mask_index"))
        if st.mask_source != "NONE":
            col.operator("cym.mask_from_selection",
                         text=t("op.mask_from_selection"), icon="RESTRICT_SELECT_OFF")
            row = col.row(align=True)
            row.prop(st, "mask_blur", text=t("prop.mask_blur"))
            row.prop(st, "mask_invert", text="", icon="ARROW_LEFTRIGHT",
                     toggle=True)
        _help(box, st, "help.mask")

        box = layout.box()
        box.label(text=t("group.scene"), icon="WORLD")
        col = box.column(align=True)
        col.prop(st, "mist_start", text=t("prop.mist_start"))
        col.prop(st, "mist_depth", text=t("prop.mist_depth"))
        col.operator("cym.fit_mist", text=t("op.fit_mist"), icon="DRIVER")
        _help(box, st, "help.mist")

        box = layout.box()
        box.label(text=t("group.debug"), icon="ZOOM_SELECTED")
        box.prop(st, "debug_tap", text="")
        box.prop(st, "skip_disabled", text=t("prop.skip_disabled"))
        _help(box, st, "help.debug")


class CYM_PT_presets(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_presets"
    bl_label = " "
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.label(text=t("panel.presets"), icon="PRESET")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        row = layout.row(align=True)
        row.prop(st, "look", text="")
        row.operator("cym.apply_look", text="", icon="IMPORT")
        _help(layout, st, "help.look")

        col = layout.column(align=True)
        col.operator("cym.preset_save", text=t("op.preset_save"),
                     icon="FILE_TICK")
        col.operator("cym.preset_load", text=t("op.preset_load"),
                     icon="FILEBROWSER")
        if st.preset_path:
            layout.label(text=bpy.path.basename(st.preset_path),
                         icon="FILE_BLANK")


class CYM_PT_preview(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_preview"
    bl_label = " "
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.label(text=t("panel.preview"), icon="SPHERE")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        _help(layout, st, "help.preview")
        col = layout.column(align=True)
        col.operator("cym.preview_build", text=t("op.preview"), icon="SPHERE")
        col.operator("cym.preview_remove", text=t("op.preview_remove"),
                     icon="TRASH")


# ------------------------------------------------- sous panneaux par etage

def _draw_stage(self, context):
    """Corps commun a tous les sous panneaux d'etage."""
    layout = self.layout
    st = context.scene.cym_settings
    group = st.stage(self.stage_key)
    if group is None:
        return
    layout.active = group.enabled

    _help(layout, st, "help." + self.stage_key)

    # La restriction au masque commande tout le reste de l'etage, donc elle
    # se lit en premier. Elle reste cachee tant qu'aucune source n'est
    # choisie: un interrupteur sans effet est pire qu'un interrupteur absent.
    if st.mask_source != "NONE":
        row = layout.row()
        row.prop(group, "masked", text=t("prop.stage.masked"),
                 icon="MOD_MASK")

    col = layout.column(align=True)
    for param in P.stage_params(self.stage_key):
        if param.prop in ("enabled", "masked"):
            continue
        col.prop(group, param.prop, text=t(param.key),
                 slider=param.kind == "v" and param.soft_mx <= 4.0)

    if self.stage_key == "ramp":
        _draw_ramp(layout, context)


def _draw_ramp(layout, context):
    """La rampe elle meme, plus le choix d'une palette de depart."""
    node = grade.ramp_node()
    if node is None:
        return
    layout.separator()
    layout.template_color_ramp(node, "color_ramp", expand=True)
    row = layout.row(align=True)
    row.operator("cym.ramp_menu", text=t("op.ramp_preset"), icon="PRESET")


def _draw_stage_header(self, context):
    group = context.scene.cym_settings.stage(self.stage_key)
    row = self.layout.row(align=True)
    if group is not None:
        row.prop(group, "enabled", text="")
    row.label(text=t("stage." + self.stage_key))


def _draw_stage_header_preset(self, context):
    row = self.layout.row(align=True)
    row.operator("cym.stage_solo", text="", icon="SOLO_OFF",
                 emboss=False).stage = self.stage_key
    row.operator("cym.stage_reset", text="", icon="LOOP_BACK",
                 emboss=False).stage = self.stage_key


def _make_stage_panel(stage, index):
    namespace = {
        "bl_idname": "CYM_PT_stage_" + stage.key,
        "bl_parent_id": CYM_PT_grade.bl_idname,
        "bl_label": " ",
        "bl_order": index,
        "bl_options": {"DEFAULT_CLOSED"} if stage.closed else set(),
        "stage_key": stage.key,
        "draw": _draw_stage,
        "draw_header": _draw_stage_header,
        "draw_header_preset": _draw_stage_header_preset,
        "poll": classmethod(lambda cls, context: grade.tree() is not None),
    }
    return type("CYM_PT_stage_" + stage.key, (CymaticsPanel, Panel), namespace)


STAGE_PANELS = tuple(_make_stage_panel(s, i)
                     for i, s in enumerate(P.STAGES))



# ------------------------------------------------------------------- ciel

class CYM_PT_sky(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_sky"
    bl_label = " "

    def draw_header(self, context):
        self.layout.label(text=t("panel.sky"), icon="WORLD")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        built = sky.world() is not None

        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("cym.sky_build",
                     text=t("op.sky_rebuild") if built else t("op.sky_build"),
                     icon="WORLD")
        if built:
            row.operator("cym.sky_sync", text="", icon="FILE_REFRESH")
            row.operator("cym.sky_delete", text="", icon="TRASH")

        layout.prop(st, "sky_preset", text=t("prop.sky_preset"))
        _help(layout, st, "help.sky")

        if not built:
            return

        row = layout.row(align=True)
        row.scale_y = 1.2
        row.operator("cym.sun_from_view", text=t("op.sun_from_view"),
                     icon="LIGHT_SUN").target = "celestial"
        row.operator("cym.sun_from_view", text="",
                     icon="SHADING_RENDERED").target = "moon"

        layout.operator("cym.sky_project", text=t("op.sky_project"),
                        icon="MESH_PLANE")
        _help(layout, st, "help.sky.ground")


def _draw_sky_section(self, context):
    layout = self.layout
    st = context.scene.cym_settings
    group = st.sky(self.section_key)
    if group is None:
        return
    enabled = getattr(group, "enabled", None)
    if enabled is not None:
        layout.active = bool(enabled)
    _help(layout, st, "help.sky." + self.section_key)

    col = layout.column(align=True)
    for param in P.sky_params(self.section_key):
        if param.prop == "enabled":
            continue
        col.prop(group, param.prop, text=t(param.key),
                 slider=param.kind == "v" and param.soft_mx <= 4.0)


def _draw_sky_header(self, context):
    group = context.scene.cym_settings.sky(self.section_key)
    row = self.layout.row(align=True)
    if group is not None and hasattr(group, "enabled"):
        row.prop(group, "enabled", text="")
    row.label(text=t("sky." + self.section_key))


def _make_sky_panel(section, index):
    namespace = {
        "bl_idname": "CYM_PT_sky_" + section.key,
        "bl_parent_id": CYM_PT_sky.bl_idname,
        "bl_label": " ",
        "bl_order": index,
        "bl_options": {"DEFAULT_CLOSED"} if section.closed else set(),
        "section_key": section.key,
        "draw": _draw_sky_section,
        "draw_header": _draw_sky_header,
        "poll": classmethod(lambda cls, context: sky.world() is not None),
    }
    return type("CYM_PT_sky_" + section.key, (CymaticsPanel, Panel), namespace)


SKY_PANELS = tuple(_make_sky_panel(s, i)
                   for i, s in enumerate(P.SKY_SECTIONS))




# ----------------------------------------------------------------- camera

class CYM_PT_camera(CymaticsPanel, Panel):
    bl_idname = "CYM_PT_camera"
    bl_label = " "
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.label(text=t("panel.camera"), icon="CAMERA_DATA")

    def draw(self, context):
        layout = self.layout
        st = context.scene.cym_settings
        _help(layout, st, "help.camera")

        row = layout.row(align=True)
        row.prop(st, "camera_preset", text="")
        row.operator("cym.camera_preset", text="", icon="IMPORT")

        cam = context.scene.camera
        if cam is None or cam.type != "CAMERA":
            layout.label(text=t("msg.no_camera"), icon="ERROR")
            layout.operator("cym.camera_preset", text=t("op.camera_new"),
                            icon="CAMERA_DATA")
            return

        box = layout.box()
        box.label(text=t("group.framing"), icon="ZOOM_SELECTED")
        box.prop(st, "frame_margin", text=t("prop.frame_margin"))
        col = box.column(align=True)
        col.operator("cym.camera_frame", text=t("op.camera_frame"),
                     icon="ZOOM_SELECTED").angle = "KEEP"
        row = col.row(align=True)
        row.operator("cym.camera_frame",
                     text=t("enum.angle.three_quarter")).angle = \
            "THREE_QUARTER"
        row.operator("cym.camera_frame",
                     text=t("enum.angle.front")).angle = "FRONT"
        row.operator("cym.camera_frame",
                     text=t("enum.angle.top")).angle = "TOP"

        data = cam.data
        box = layout.box()
        box.label(text=t("group.lens"), icon="CAMERA_DATA")
        col = box.column(align=True)
        col.prop(data, "type", text="")
        if data.type == "ORTHO":
            col.prop(data, "ortho_scale")
        else:
            col.prop(data, "lens")
            col.prop(data, "sensor_width")
        col.prop(data, "shift_y")

        box = layout.box()
        box.label(text=t("group.dof"), icon="CON_CAMERASOLVER")
        box.prop(data.dof, "use_dof", text=t("prop.use_dof"))
        col = box.column(align=True)
        col.active = data.dof.use_dof
        col.prop(data.dof, "aperture_fstop")
        col.prop(data.dof, "focus_object", text=t("prop.focus_object"))
        if data.dof.focus_object is None:
            col.prop(data.dof, "focus_distance")
        col.operator("cym.camera_focus", text=t("op.camera_focus"),
                     icon="RESTRICT_SELECT_OFF")

        box = layout.box()
        box.label(text=t("group.guides"), icon="GRID")
        col = box.column(align=True)
        col.prop(data, "show_composition_thirds",
                 text=t("prop.guide_thirds"))
        col.prop(data, "show_composition_golden",
                 text=t("prop.guide_golden"))
        col.prop(data, "show_composition_center_diagonal",
                 text=t("prop.guide_diagonal"))
        col.prop(data, "show_passepartout", text=t("prop.passepartout"))
        if data.show_passepartout:
            col.prop(data, "passepartout_alpha", text="")


CLASSES = ((CYM_PT_main, CYM_PT_sky) + SKY_PANELS
           + (CYM_PT_camera, CYM_PT_surface, CYM_PT_grade)
           + STAGE_PANELS + (CYM_PT_presets, CYM_PT_preview))


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
