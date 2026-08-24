# -*- coding: utf-8 -*-
"""Operateurs de l'addon.

Trois familles:

  - mise en place: installer le systeme, l'appliquer, revenir en arriere
  - etage image: construire, reconstruire, diagnostiquer, remettre a zero
  - calages automatiques: plage de brouillard et mise au point deduites de
    la scene, parce que ce sont les deux reglages qu'on ne peut pas deviner
    et qui font croire que l'etage ne marche pas quand ils sont faux
"""

import json
import os

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import Operator

from . import (camera, engines, grade, params as P, properties,
               shader, sky)
from .i18n import t

PRESET_VERSION = 2


# --------------------------------------------------------------- helpers

def _has_group():
    return shader.GROUP_NAME in bpy.data.node_groups


def _objects_in_scope(context):
    """Objets vises selon la portee choisie, banc d'essai exclu."""
    scope = context.scene.cym_settings.apply_to
    if scope == "ALL":
        source = context.scene.objects
    elif scope == "VISIBLE":
        source = [o for o in context.scene.objects if o.visible_get()]
    else:
        source = context.selected_objects
    return [o for o in source if not o.name.startswith("CYM_P_")]


def _target_materials(context):
    """Materiaux vises, sans doublon, dans l'ordre de rencontre."""
    mats, seen = [], set()
    for obj in _objects_in_scope(context):
        for slot in obj.material_slots:
            m = slot.material
            if m is not None and m.name not in seen:
                seen.add(m.name)
                mats.append(m)
    return mats


def _apply_to_materials(context, mats):
    st = context.scene.cym_settings
    for mat in mats:
        shader.stylize_material(mat, st.palette, st.surface)
        node = shader._group_node_of(mat)
        if node is not None:
            shader.apply_settings(node, {"Light Gain": st.light_gain})
    return len(mats)


def _build_grade(context):
    st = context.scene.cym_settings
    grade.set_mist_range(st.mist_start, st.mist_depth)
    nt = grade.build_grade(values=properties.collect(context.scene),
                           assign=st.attached,
                           skip_disabled=st.skip_disabled)
    properties.push_all(context.scene)
    if st.debug_tap:
        grade.set_output(st.debug_tap)
    return nt


class _Described:
    """Infobulle prise dans les locales plutot que dans la docstring."""

    desc_key = ""

    @classmethod
    def description(cls, context, properties_):
        return t(cls.desc_key) if cls.desc_key else ""


# ---------------------------------------------------------- mise en place

class CYM_OT_install(_Described, Operator):
    bl_idname = "cym.install"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.install.desc"

    def execute(self, context):
        shader.build_group()
        _build_sky(context)
        context.scene.view_settings.view_transform = "Standard"
        self.report({"INFO"}, t("msg.installed"))
        return {"FINISHED"}


class CYM_OT_apply(_Described, Operator):
    bl_idname = "cym.apply"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.apply.desc"

    def execute(self, context):
        mats = _target_materials(context)
        if not mats:
            self.report({"WARNING"}, t("msg.no_selection"))
            return {"CANCELLED"}
        if not _has_group():
            shader.build_group()
        count = _apply_to_materials(context, mats)
        self.report({"INFO"}, t("msg.applied", count=count))
        return {"FINISHED"}


class CYM_OT_restore(_Described, Operator):
    bl_idname = "cym.restore"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.restore.desc"

    everything: BoolProperty(default=False, options={"SKIP_SAVE"})

    def execute(self, context):
        mats = (list(bpy.data.materials) if self.everything
                else _target_materials(context))
        count = 0
        for mat in mats:
            if mat.use_nodes and shader._group_node_of(mat) is not None:
                shader.restore_material(mat)
                count += 1
        self.report({"INFO"}, t("msg.restored", count=count))
        return {"FINISHED"}


class CYM_OT_repropagate(_Described, Operator):
    """Repropage palette et matiere sans reconvertir les materiaux."""

    bl_idname = "cym.repropagate"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.repropagate.desc"

    def execute(self, context):
        st = context.scene.cym_settings
        names = None
        if st.apply_to != "ALL":
            names = {m.name for m in _target_materials(context)}
        touched = shader.set_preset(st.palette, st.surface, only=names)
        for name in touched:
            node = shader._group_node_of(bpy.data.materials[name])
            if node is not None:
                shader.apply_settings(node, {"Light Gain": st.light_gain})
        self.report({"INFO"}, t("msg.applied", count=len(touched)))
        return {"FINISHED"}


class CYM_OT_oneclick(_Described, Operator):
    """Chaine complete: shader sur la portee choisie en gardant les
    textures, puis etage compositing assorti."""

    bl_idname = "cym.oneclick"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.oneclick.desc"

    def execute(self, context):
        st = context.scene.cym_settings
        mats = _target_materials(context)
        if not mats:
            self.report({"WARNING"}, t("msg.no_selection"))
            return {"CANCELLED"}
        shader.build_group()
        _build_sky(context)
        context.scene.view_settings.view_transform = "Standard"
        count = _apply_to_materials(context, mats)
        properties.apply_look(context.scene, st.look)
        _build_grade(context)
        self.report({"INFO"}, "%s / %s"
                    % (t("msg.applied", count=count), t("msg.grade_built")))
        return {"FINISHED"}


# ------------------------------------------------------------- etage image

class CYM_OT_grade_build(_Described, Operator):
    bl_idname = "cym.grade_build"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.grade_build.desc"

    def execute(self, context):
        _build_grade(context)
        self.report({"INFO"}, t("msg.grade_built"))
        return {"FINISHED"}


class CYM_OT_grade_delete(_Described, Operator):
    bl_idname = "cym.grade_delete"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.grade_delete.desc"

    @classmethod
    def poll(cls, context):
        return grade.tree() is not None

    def execute(self, context):
        grade.grade_delete()
        self.report({"INFO"}, t("msg.grade_deleted"))
        return {"FINISHED"}


class CYM_OT_grade_sync(_Described, Operator):
    """Relit le graphe et aligne les curseurs dessus."""

    bl_idname = "cym.grade_sync"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.grade_sync.desc"

    @classmethod
    def poll(cls, context):
        return grade.tree() is not None

    def execute(self, context):
        count = properties.sync_from_grade(context.scene)
        self.report({"INFO"}, t("msg.synced", count=count))
        return {"FINISHED"}


class CYM_OT_apply_look(_Described, Operator):
    bl_idname = "cym.apply_look"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.apply_look.desc"

    def execute(self, context):
        st = context.scene.cym_settings
        done = properties.apply_look(context.scene, st.look)
        self.report({"INFO"}, t("msg.look_applied", count=len(done)))
        return {"FINISHED"}


class CYM_OT_stage_reset(_Described, Operator):
    bl_idname = "cym.stage_reset"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.stage_reset.desc"

    stage: StringProperty(default="")

    def execute(self, context):
        count = properties.reset_stage(context.scene, self.stage)
        self.report({"INFO"}, t("msg.stage_reset", count=count))
        return {"FINISHED"}


class CYM_OT_stage_solo(_Described, Operator):
    """N'active que cet etage. Second appel: tout est rallume.

    Regler un etage a l'aveugle au milieu de douze autres ne marche pas.
    Le solo isole sa contribution, exactement comme sur une console de son.
    """

    bl_idname = "cym.stage_solo"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.stage_solo.desc"

    stage: StringProperty(default="")

    def execute(self, context):
        st = context.scene.cym_settings
        others = [k for k in P.STAGE_KEYS if k != self.stage]
        soloed = all(not getattr(st.stage(k), "enabled", False)
                     for k in others)
        for key in P.STAGE_KEYS:
            group = st.stage(key)
            if group is None:
                continue
            group.enabled = True if soloed else (key == self.stage)
        return {"FINISHED"}


class CYM_OT_stages_all(_Described, Operator):
    bl_idname = "cym.stages_all"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.stages_all.desc"

    enable: BoolProperty(default=True)

    def execute(self, context):
        st = context.scene.cym_settings
        for key in P.STAGE_KEYS:
            group = st.stage(key)
            if group is not None:
                group.enabled = self.enable
        return {"FINISHED"}


class CYM_OT_ramp_preset(_Described, Operator):
    """Charge une palette dans la rampe de remap."""

    bl_idname = "cym.ramp_preset"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.ramp_preset.desc"

    preset: StringProperty(default="ink_duotone")
    interpolation: StringProperty(default="")

    @classmethod
    def poll(cls, context):
        return grade.ramp_node() is not None

    def execute(self, context):
        count = grade.set_ramp(self.preset, self.interpolation or None)
        if not count:
            self.report({"WARNING"}, t("msg.no_ramp"))
            return {"CANCELLED"}
        context.scene.cym_settings.stage("ramp").enabled = True
        self.report({"INFO"}, t("msg.ramp_set", count=count))
        return {"FINISHED"}


class CYM_OT_ramp_menu(Operator):
    """Menu des palettes, pour ne pas empiler six boutons dans le panneau."""

    bl_idname = "cym.ramp_menu"
    bl_label = ""
    bl_property = "preset"

    preset: EnumProperty(
        items=lambda self, ctx: [(k, k.replace("_", " ").title(), "")
                                 for k in grade.RAMP_KEYS])

    @classmethod
    def description(cls, context, properties_):
        return t("op.ramp_preset.desc")

    def execute(self, context):
        bpy.ops.cym.ramp_preset(preset=self.preset)
        return {"FINISHED"}

    def invoke(self, context, event):
        context.window_manager.invoke_search_popup(self)
        return {"RUNNING_MODAL"}


class CYM_OT_mask_from_selection(_Described, Operator):
    """Prend la selection comme sujet du masque.

    Selon la source choisie, cela remplit le champ cryptomatte avec les noms
    des objets ou pose un index sur eux. Les deux voies existent parce que la
    premiere ne touche a rien et que la seconde survit a un renommage.
    """

    bl_idname = "cym.mask_from_selection"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.mask_from_selection.desc"

    @classmethod
    def poll(cls, context):
        return bool(context.selected_objects)

    def execute(self, context):
        st = context.scene.cym_settings
        objects = [o for o in context.selected_objects
                   if not o.name.startswith("CYM_P_")]
        if not objects:
            self.report({"WARNING"}, t("msg.no_selection"))
            return {"CANCELLED"}

        if st.mask_source in ("NONE", "CRYPTO_OBJECT"):
            st.mask_source = "CRYPTO_OBJECT"
            st.mask_id = ", ".join(o.name for o in objects)
        elif st.mask_source == "CRYPTO_MATERIAL":
            names = []
            for obj in objects:
                for slot in obj.material_slots:
                    if slot.material and slot.material.name not in names:
                        names.append(slot.material.name)
            st.mask_id = ", ".join(names)
        elif st.mask_source == "INDEX_OBJECT":
            for obj in objects:
                obj.pass_index = st.mask_index
        else:
            for obj in objects:
                for slot in obj.material_slots:
                    if slot.material:
                        slot.material.pass_index = st.mask_index
        self.report({"INFO"}, t("msg.mask_set", count=len(objects)))
        return {"FINISHED"}


class CYM_OT_viewport_preview(_Described, Operator):
    """Bascule l'apercu de l'etage image dans la vue 3D."""

    bl_idname = "cym.viewport_preview"
    bl_label = ""
    bl_options = {"REGISTER"}
    desc_key = "op.viewport_preview.desc"

    def execute(self, context):
        st = context.scene.cym_settings
        st.viewport_preview = ("DISABLED" if st.viewport_preview != "DISABLED"
                               else "CAMERA")
        return {"FINISHED"}



# ------------------------------------------------------------------- ciel

def _build_sky(context):
    st = context.scene.cym_settings
    w = sky.build_sky(values=properties.collect_sky(context.scene))
    properties.push_sky_all(context.scene)
    return w


class CYM_OT_sky_build(_Described, Operator):
    bl_idname = "cym.sky_build"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.sky_build.desc"

    def execute(self, context):
        _build_sky(context)
        self.report({"INFO"}, t("msg.sky_built"))
        return {"FINISHED"}


class CYM_OT_sky_delete(_Described, Operator):
    bl_idname = "cym.sky_delete"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.sky_delete.desc"

    @classmethod
    def poll(cls, context):
        return sky.world() is not None

    def execute(self, context):
        sky.delete_sky()
        self.report({"INFO"}, t("msg.sky_deleted"))
        return {"FINISHED"}


class CYM_OT_sky_sync(_Described, Operator):
    """Relit le monde et aligne les curseurs dessus."""

    bl_idname = "cym.sky_sync"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.sky_sync.desc"

    @classmethod
    def poll(cls, context):
        return sky.world() is not None

    def execute(self, context):
        count = properties.sync_from_sky(context.scene)
        self.report({"INFO"}, t("msg.synced", count=count))
        return {"FINISHED"}


class CYM_OT_sun_from_view(_Described, Operator):
    """Place le corps celeste dans la direction du regard.

    Orienter une lumiere par deux curseurs d'angle demande de se
    representer la scene de tete. Tourner la vue jusqu'a voir ce qu'on veut
    eclairer, puis cliquer, ne demande rien du tout.
    """

    bl_idname = "cym.sun_from_view"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.sun_from_view.desc"

    target: StringProperty(default="celestial")

    @classmethod
    def poll(cls, context):
        return context.region_data is not None

    def execute(self, context):
        import math

        from mathutils import Vector

        rv3d = context.region_data
        if rv3d is None:
            self.report({"WARNING"}, t("msg.no_view"))
            return {"CANCELLED"}
        # Direction qui va du sujet vers l'oeil: c'est la que doit se
        # trouver la source pour eclairer ce qu'on regarde.
        direction = (rv3d.view_rotation @ Vector((0.0, 0.0, 1.0))).normalized()
        elevation = math.asin(max(-1.0, min(1.0, direction.z)))
        azimuth = math.atan2(direction.y, direction.x)

        st = context.scene.cym_settings
        if self.target == "moon":
            group = st.sky("moon")
            group.elevation = elevation
            group.azimuth = azimuth
        else:
            group = st.sky("celestial")
            group.elevation = elevation
            group.azimuth = azimuth
        sky.sync_sun_lamp(properties.collect_sky(context.scene))
        self.report({"INFO"}, t("msg.sun_placed",
                                elev=round(math.degrees(elevation)),
                                azim=round(math.degrees(azimuth))))
        return {"FINISHED"}



class CYM_OT_sky_project(_Described, Operator):
    """Projette le ciel sur la geometrie selectionnee.

    Sans objet selectionne, un plan est cree sous la scene. C'est le cas le
    plus frequent: on veut un sol qui prolonge le fond, et le dessiner a la
    main pour ensuite lui poser le bon materiau est du travail perdu.
    """

    bl_idname = "cym.sky_project"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.sky_project.desc"

    size: bpy.props.FloatProperty(default=400.0, min=1.0, max=100000.0)

    @classmethod
    def poll(cls, context):
        return sky.tree() is not None

    def execute(self, context):
        values = properties.collect_sky(context.scene)
        targets = [o for o in context.selected_objects
                   if hasattr(o.data, "materials")
                   and not o.name.startswith("CYM_P_")]
        created = False
        if not targets:
            bpy.ops.mesh.primitive_plane_add(size=self.size,
                                             location=(0.0, 0.0, 0.0))
            plane = context.object
            plane.name = "CYM_SkyGroundPlane"
            targets = [plane]
            created = True

        count = 0
        for obj in targets:
            if sky.project_on_object(obj, values) is not None:
                count += 1
        if created:
            self.report({"INFO"}, t("msg.projected_plane", count=count))
        else:
            self.report({"INFO"}, t("msg.projected", count=count))
        return {"FINISHED"}



# ---------------------------------------------------- mode moteur et camera

class CYM_OT_engine_apply(_Described, Operator):
    """Pose un mode moteur entier: shader, matiere, image, ciel, camera.

    Aucun des quatre etages ne suffit seul. La lumiere du shader sans le
    brouillard de l'image ne ressemble a rien, et l'inverse non plus: c'est
    pour cela que le mode les pose ensemble.
    """

    bl_idname = "cym.engine_apply"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.engine_apply.desc"

    set_camera: BoolProperty(default=True)

    def execute(self, context):
        st = context.scene.cym_settings
        data = engines.spec(st.engine)
        if not data:
            self.report({"WARNING"}, t("msg.no_engine"))
            return {"CANCELLED"}

        st.palette = data["palette"]
        st.surface = data["surface"]
        st.look = data["look"]
        st.light_gain = data.get("light_gain", st.light_gain)

        shader.build_group()
        mats = _target_materials(context)
        count = _apply_to_materials(context, mats) if mats else 0
        if not mats:
            shader.set_preset(data["palette"], data["surface"])

        properties.apply_sky(context.scene, data["sky"])
        _build_sky(context)
        properties.apply_look(context.scene, data["look"])
        _build_grade(context)
        context.scene.view_settings.view_transform = "Standard"

        if self.set_camera and data.get("camera"):
            st.camera_preset = data["camera"]
            camera.apply_camera(data["camera"])
        self.report({"INFO"}, t("msg.engine_applied",
                                name=st.engine.replace("_", " "),
                                count=count))
        return {"FINISHED"}


class CYM_OT_camera_preset(_Described, Operator):
    bl_idname = "cym.camera_preset"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.camera_preset.desc"

    def execute(self, context):
        st = context.scene.cym_settings
        cam = camera.apply_camera(st.camera_preset)
        if cam is None:
            self.report({"WARNING"}, t("msg.no_camera"))
            return {"CANCELLED"}
        self.report({"INFO"}, t("msg.camera_set",
                                name=st.camera_preset.replace("_", " "),
                                lens=round(cam.data.lens)))
        return {"FINISHED"}


class CYM_OT_camera_frame(_Described, Operator):
    """Cadre la selection sans toucher a la focale.

    On recule au lieu de zoomer: changer la focale changerait la
    perspective, donc le plan lui meme.
    """

    bl_idname = "cym.camera_frame"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.camera_frame.desc"

    angle: StringProperty(default="KEEP")

    def execute(self, context):
        import math

        st = context.scene.cym_settings
        angles = {
            "KEEP": (None, None),
            "THREE_QUARTER": (math.radians(22.0), math.radians(55.0)),
            "FRONT": (math.radians(8.0), math.radians(-90.0)),
            "TOP": (math.radians(78.0), math.radians(-90.0)),
        }
        elevation, azimuth = angles.get(self.angle, (None, None))
        cam = camera.frame_selection(margin=st.frame_margin,
                                     elevation=elevation, azimuth=azimuth)
        if cam is None:
            self.report({"WARNING"}, t("msg.no_selection"))
            return {"CANCELLED"}
        self.report({"INFO"}, t("msg.framed"))
        return {"FINISHED"}


class CYM_OT_camera_focus(_Described, Operator):
    """Met au point sur l'objet actif, et garde le lien."""

    bl_idname = "cym.camera_focus"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.camera_focus.desc"

    @classmethod
    def poll(cls, context):
        return context.active_object is not None

    def execute(self, context):
        cam = camera.focus_on(context.active_object)
        if cam is None:
            self.report({"WARNING"}, t("msg.no_camera"))
            return {"CANCELLED"}
        self.report({"INFO"}, t("msg.focus_linked",
                                name=context.active_object.name))
        return {"FINISHED"}


# ----------------------------------------------------------- calages autos

_GEOMETRY_TYPES = {"MESH", "CURVE", "SURFACE", "META", "FONT"}


def _scene_depth_range(context):
    """Distances min et max entre la camera et la geometrie visible.

    Mesurees sur les coins des boites englobantes, ce qui suffit largement:
    on cherche un ordre de grandeur, pas une profondeur au centimetre.
    Renvoie None sans camera ou sans geometrie, cas ou un calage automatique
    n'aurait aucun sens.
    """
    from mathutils import Vector

    cam = context.scene.camera
    if cam is None:
        return None
    origin = cam.matrix_world.translation
    near = far = None
    for obj in context.scene.objects:
        if obj.type not in _GEOMETRY_TYPES:
            continue
        if not obj.visible_get() or obj.name.startswith("CYM_P_"):
            continue
        mw = obj.matrix_world
        for corner in obj.bound_box:
            dist = ((mw @ Vector(corner)) - origin).length
            near = dist if near is None else min(near, dist)
            far = dist if far is None else max(far, dist)
    if near is None:
        return None
    return near, far


class CYM_OT_fit_mist(_Described, Operator):
    """Cale la plage de brouillard sur la profondeur reelle de la scene."""

    bl_idname = "cym.fit_mist"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.fit_mist.desc"

    def execute(self, context):
        rng = _scene_depth_range(context)
        if rng is None:
            self.report({"WARNING"}, t("msg.no_camera"))
            return {"CANCELLED"}
        near, far = rng
        st = context.scene.cym_settings
        st.mist_start = max(0.0, near * 0.9)
        st.mist_depth = max(0.1, (far - near) * 1.1)
        st.stage("outline").depth_range = max(1.0, far * 1.15)
        self.report({"INFO"}, t("msg.mist_fitted", start=round(st.mist_start,
                                                               2),
                                depth=round(st.mist_depth, 2)))
        return {"FINISHED"}


class CYM_OT_focus_selected(_Described, Operator):
    """Met au point sur l'objet actif, depuis la camera."""

    bl_idname = "cym.focus_selected"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.focus_selected.desc"

    @classmethod
    def poll(cls, context):
        return context.scene.camera is not None and context.active_object

    def execute(self, context):
        cam = context.scene.camera
        obj = context.active_object
        dist = (obj.matrix_world.translation
                - cam.matrix_world.translation).length
        st = context.scene.cym_settings
        st.stage("depth").focus = dist
        st.stage("depth").enabled = True
        self.report({"INFO"}, t("msg.focus_set", value=round(dist, 2)))
        return {"FINISHED"}


# -------------------------------------------------------------- presets

def _preset_payload(scene):
    st = scene.cym_settings
    return {
        "version": PRESET_VERSION,
        "kit": "cymatics",
        "palette": st.palette,
        "surface": st.surface,
        "look": st.look,
        "light_gain": st.light_gain,
        "mist_start": st.mist_start,
        "mist_depth": st.mist_depth,
        "values": {k: (list(v) if isinstance(v, tuple) else v)
                   for k, v in properties.collect(scene).items()},
    }


def _apply_payload(scene, data):
    st = scene.cym_settings
    for key in ("palette", "surface", "look"):
        value = data.get(key)
        if value:
            try:
                setattr(st, key, value)
            except TypeError:
                pass
    for key in ("light_gain", "mist_start", "mist_depth"):
        if key in data:
            setattr(st, key, float(data[key]))
    count = 0
    for path, value in (data.get("values") or {}).items():
        param = P.BY_PATH.get(path)
        group = st.stage(param.stage) if param else None
        if group is None:
            continue
        try:
            setattr(group, param.prop,
                    tuple(value) if param.kind in ("c", "k") else value)
            count += 1
        except (TypeError, ValueError):
            continue
    return count


class CYM_OT_preset_save(_Described, Operator):
    bl_idname = "cym.preset_save"
    bl_label = ""
    bl_options = {"REGISTER"}
    desc_key = "op.preset_save.desc"

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})

    def invoke(self, context, event):
        if not self.filepath:
            self.filepath = "ca_look.json"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        path = bpy.path.ensure_ext(bpy.path.abspath(self.filepath), ".json")
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(_preset_payload(context.scene), fh, indent=2,
                          sort_keys=True)
        except OSError as err:
            self.report({"ERROR"}, str(err))
            return {"CANCELLED"}
        context.scene.cym_settings.preset_path = path
        self.report({"INFO"}, t("msg.preset_saved",
                                name=os.path.basename(path)))
        return {"FINISHED"}


class CYM_OT_preset_load(_Described, Operator):
    bl_idname = "cym.preset_load"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.preset_load.desc"

    filepath: StringProperty(subtype="FILE_PATH")
    filter_glob: StringProperty(default="*.json", options={"HIDDEN"})
    rebuild: BoolProperty(default=True)

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        path = bpy.path.abspath(self.filepath)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as err:
            self.report({"ERROR"}, str(err))
            return {"CANCELLED"}
        if data.get("kit") != "cymatics":
            self.report({"ERROR"}, t("msg.preset_foreign"))
            return {"CANCELLED"}
        count = _apply_payload(context.scene, data)
        context.scene.cym_settings.preset_path = path
        if self.rebuild and grade.tree() is None:
            _build_grade(context)
        self.report({"INFO"}, t("msg.preset_loaded", count=count))
        return {"FINISHED"}


# -------------------------------------------------------------- banc d'essai

class CYM_OT_preview_build(_Described, Operator):
    bl_idname = "cym.preview_build"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.preview.desc"

    def execute(self, context):
        if not _has_group():
            shader.build_group()
        shader.build_preview(context.scene.cym_settings.palette)
        lc = context.view_layer.layer_collection.children.get(
            shader.PREVIEW_COLLECTION)
        if lc is not None:
            lc.exclude = False
        self.report({"INFO"}, t("msg.preview_built"))
        return {"FINISHED"}


class CYM_OT_preview_remove(_Described, Operator):
    bl_idname = "cym.preview_remove"
    bl_label = ""
    bl_options = {"REGISTER", "UNDO"}
    desc_key = "op.preview_remove.desc"

    @classmethod
    def poll(cls, context):
        return shader.PREVIEW_COLLECTION in bpy.data.collections

    def execute(self, context):
        col = bpy.data.collections.get(shader.PREVIEW_COLLECTION)
        if col is not None:
            for obj in list(col.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)
        self.report({"INFO"}, t("msg.preview_removed"))
        return {"FINISHED"}


CLASSES = (
    CYM_OT_install, CYM_OT_apply, CYM_OT_restore, CYM_OT_repropagate,
    CYM_OT_oneclick, CYM_OT_grade_build, CYM_OT_grade_delete, CYM_OT_grade_sync,
    CYM_OT_apply_look, CYM_OT_stage_reset, CYM_OT_stage_solo, CYM_OT_stages_all,
    CYM_OT_ramp_preset, CYM_OT_ramp_menu, CYM_OT_mask_from_selection,
    CYM_OT_viewport_preview, CYM_OT_sky_build, CYM_OT_sky_delete,
    CYM_OT_sky_sync, CYM_OT_sun_from_view, CYM_OT_sky_project,
    CYM_OT_engine_apply, CYM_OT_camera_preset, CYM_OT_camera_frame,
    CYM_OT_camera_focus, CYM_OT_fit_mist, CYM_OT_focus_selected,
    CYM_OT_preset_save, CYM_OT_preset_load, CYM_OT_preview_build,
    CYM_OT_preview_remove,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
