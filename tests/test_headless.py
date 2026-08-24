# SPDX-License-Identifier: GPL-3.0-or-later
"""Chaine complete: shader, etage image, masques, presets.

    blender --background --factory-startup --python tests/test_headless.py

Sort en code non nul des la premiere rupture, donc utilisable en CI.
"""

import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bpy  # noqa: E402

FAIL = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label + (" | " + detail if detail else ""))
    if not cond:
        FAIL.append(label)



def skip(label, reason):
    print("  SKIP " + label + " | " + reason)


def gpu_available():
    """Vrai si le rendu peut s'executer sans faire tomber le processus.

    EEVEE a besoin d'un contexte GPU. Sous Linux sans libEGL, l'appel au
    rendu se termine par un abandon du processus, pas par une exception:
    impossible de le rattraper, donc on ne l'appelle pas.
    """
    import ctypes.util

    if os.environ.get("CYM_NO_RENDER"):
        return False
    if sys.platform.startswith("linux"):
        return ctypes.util.find_library("EGL") is not None
    return True


def section(name):
    print("\n=== %s ===" % name)


try:
    section("import")
    import cymatics
    from cymatics import grade, params, properties, shader
    check("import package", True)

    section("register")
    cymatics.register()
    check("register", hasattr(bpy.types.Scene, "cym_settings"))
    scene = bpy.context.scene
    st = scene.cym_settings
    check("groupes d'etage", all(st.stage(k) is not None for k in params.STAGE_KEYS))

    section("shader")
    ng = shader.build_group()
    check("node group cree", ng is not None and ng.name == shader.GROUP_NAME)
    names = [s.name for s in ng.interface.items_tree if getattr(s, "in_out", "") == "INPUT"]
    for wanted in ("Alpha", "Light Wrap", "Rim Backlight", "Hatch Amount",
                   "Hatch Scale", "Hatch Angle", "Emission Color", "Emission Strength"):
        check("socket " + wanted, wanted in names)
    check("aucun noeud orphelin",
          all(n.bl_idname in ("NodeGroupInput", "NodeGroupOutput") or n.outputs and any(
              o.is_linked for o in n.outputs) for n in ng.nodes),
          "noeuds sans sortie branchee: %s" % [n.name for n in ng.nodes
                                               if n.bl_idname not in ("NodeGroupOutput",)
                                               and n.outputs and not any(o.is_linked for o in n.outputs)])
    out_node = next(n for n in ng.nodes if n.bl_idname == "NodeGroupOutput")
    check("sortie branchee", out_node.inputs[0].is_linked)

    shader.build_world(preset="ember_forge")
    check("monde cree", bpy.data.worlds.get("CYM_World") is not None)

    section("materiau")
    bpy.ops.mesh.primitive_uv_sphere_add()
    obj = bpy.context.object
    mat = bpy.data.materials.new("TestMat")
    mat.use_nodes = True
    obj.data.materials.append(mat)
    shader.stylize_material(mat, "jade_dusk", "stone")
    node = shader._group_node_of(mat)
    check("groupe pose sur le materiau", node is not None)
    check("sortie materiau branchee",
          any(n.type == "OUTPUT_MATERIAL" and n.inputs["Surface"].is_linked
              for n in mat.node_tree.nodes))
    shader.restore_material(mat)
    check("restauration", shader._group_node_of(mat) is None)
    shader.stylize_material(mat, "ink_wash", "cloth")

    section("reconstruction du groupe")
    before = {s.name: (tuple(s.default_value) if hasattr(s.default_value, "__len__")
                       else s.default_value)
              for s in shader._group_node_of(mat).inputs if not s.is_linked
              and s.type != "VECTOR"}
    shader.build_group()
    node = shader._group_node_of(mat)
    after = {s.name: (tuple(s.default_value) if hasattr(s.default_value, "__len__")
                      else s.default_value)
             for s in node.inputs if not s.is_linked and s.type != "VECTOR"}
    check("valeurs preservees a la reconstruction", before == after,
          "%s" % [k for k in before if before[k] != after.get(k)])

    section("etage compositing")
    bpy.ops.object.camera_add(location=(0, -8, 2))
    scene.camera = bpy.context.object
    grade.set_mist_range(5.0, 40.0)
    nt = grade.build_grade("jade_dusk", values=properties.collect(scene))
    check("groupe compositing", nt is not None)
    check("attache a la scene", scene.compositing_node_group is nt)
    go = nt.nodes.get("CYM_Output")
    check("sortie du groupe branchee", go is not None and go.inputs[0].is_linked)

    missing_values = [p.ident for p in params.VALUE_PARAMS if p.ident not in nt.nodes]
    check("tous les noeuds Value poses", not missing_values, str(missing_values))
    missing_colors = [p.ident for p in params.COLOR_PARAMS if p.ident not in nt.nodes]
    check("tous les noeuds couleur poses", not missing_colors, str(missing_colors))
    missing_taps = [params.STAGE_KEYS[i] for i in range(len(params.STAGE_KEYS))
                    if grade.TAP_PREFIX + params.STAGE_KEYS[i] not in nt.nodes]
    check("tous les etages construits", not missing_taps, str(missing_taps))

    unlinked = [n.name for n in nt.nodes
                if n.bl_idname not in ("NodeGroupOutput", "NodeFrame")
                and n.outputs and not any(o.is_linked for o in n.outputs)]
    check("aucun noeud orphelin dans l'etage", not unlinked, str(unlinked))

    section("ecriture des reglages")
    for path in ("grade.saturation", "outline.strength", "fog.strength",
                 "paint.size", "vignette.amount", "input.exposure",
                 "poster.steps", "depth.focus", "glare.threshold",
                 "lens.dispersion", "grain.amount", "canvas.amount",
                 "sharpen.amount"):
        grade.set_control(path, 0.42 if path != "poster.steps" else 7.0)
    got = grade.get_controls()
    check("relecture des reglages", abs(got.get("grade.saturation", 0) - 0.42) < 1e-4,
          str(got.get("grade.saturation")))
    check("get_controls complet", len(got) >= 60, str(len(got)))

    grade.set_control("outline.color", (1.0, 0.0, 0.0, 1.0))
    check("ecriture couleur", tuple(grade.get_control("outline.color"))[0] == 1.0)
    grade.set_control("paint.kind", "Classic")
    grade.set_control("glare.kind", "Streaks")
    grade.set_control("paint.uniformity", 12)
    check("ecriture menu et entier", True)

    section("proprietes de scene")
    st.stage("grade").saturation = 1.9
    check("propriete vers graphe",
          abs(grade.get_control("grade.saturation") - 1.9) < 1e-4,
          str(grade.get_control("grade.saturation")))
    st.stage("outline").enabled = True
    check("interrupteur vers graphe",
          grade.get_control("outline.enabled") == 1.0)
    n = properties.sync_from_grade(scene)
    check("relecture vers proprietes", n > 0, "%d reglages" % n)
    properties.push_all(scene)
    check("push_all", True)

    section("ambiances")
    for look in grade.GRADE_KEYS:
        done = properties.apply_look(scene, look)
        if not done:
            check("look " + look, False)
            break
    else:
        check("les %d ambiances s'appliquent" % len(grade.GRADE_KEYS), True)
    for palette in shader.PRESETS:
        shader.set_preset(palette)
    check("les %d palettes s'appliquent" % len(shader.PRESETS), True)

    section("diagnostic")
    tap_list = grade.taps()
    check("sorties de diagnostic", len(tap_list) >= len(params.STAGE_KEYS), str(len(tap_list)))
    for tap in tap_list:
        if grade.set_output(tap) is None:
            check("sortie " + tap, False)
            break
    else:
        check("chaque sortie se branche", True)
    grade.set_output(None)

    section("animation du grain")
    check("driver grain", grade.set_grain_animation(True))
    check("driver retire", grade.set_grain_animation(False))

    section("operateurs")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    check("oneclick", bpy.ops.cym.oneclick() == {"FINISHED"})
    check("fit_mist", bpy.ops.cym.fit_mist() == {"FINISHED"})
    check("focus_selected", bpy.ops.cym.focus_selected() == {"FINISHED"})
    check("grade_sync", bpy.ops.cym.grade_sync() == {"FINISHED"})
    check("stage_solo", bpy.ops.cym.stage_solo(stage="fog") == {"FINISHED"})
    check("solo isole bien", st.stage("fog").enabled and not st.stage("glare").enabled)
    bpy.ops.cym.stage_solo(stage="fog")
    check("solo relache", st.stage("glare").enabled)
    check("stages_all off", bpy.ops.cym.stages_all(enable=False) == {"FINISHED"})
    bpy.ops.cym.stages_all(enable=True)
    check("stage_reset", bpy.ops.cym.stage_reset(stage="grade") == {"FINISHED"})
    check("repropagate", bpy.ops.cym.repropagate() == {"FINISHED"})
    check("preview_build", bpy.ops.cym.preview_build() == {"FINISHED"})
    check("preview_remove", bpy.ops.cym.preview_remove() == {"FINISHED"})
    check("restore", bpy.ops.cym.restore() == {"FINISHED"})
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    check("apply", bpy.ops.cym.apply() == {"FINISHED"})

    section("presets sur disque")
    tmp = os.path.join(os.environ.get("TEMP", "."), "ca_test_preset.json")
    from cymatics import operators
    import json
    payload = operators._preset_payload(scene)
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    st.stage("grade").saturation = 0.1
    with open(tmp, encoding="utf-8") as fh:
        n = operators._apply_payload(scene, json.load(fh))
    check("preset relu", n >= 60, "%d reglages" % n)
    check("valeur restituee",
          abs(st.stage("grade").saturation - payload["values"]["grade.saturation"]) < 1e-4)
    os.remove(tmp)

    section("skip_disabled")
    st.stage("grain").enabled = False
    nt2 = grade.build_grade(values=properties.collect(scene), skip_disabled=True)
    check("etage coupe absent du graphe",
          grade.TAP_PREFIX + "grain" not in nt2.nodes)
    st.stage("grain").enabled = True
    grade.build_grade(values=properties.collect(scene))
    check("etage revenu", grade.TAP_PREFIX + "grain" in grade.tree().nodes)


    section("remap par rampe")
    check("etage rampe construit", grade.TAP_PREFIX + "ramp" in grade.tree().nodes)
    check("noeud de rampe", grade.ramp_node() is not None)
    for preset in grade.RAMP_KEYS:
        if not grade.set_ramp(preset):
            check("palette " + preset, False)
            break
    else:
        check("les %d palettes de rampe se chargent" % len(grade.RAMP_KEYS), True)
    check("taquets poses", len(grade.ramp_node().color_ramp.elements) >= 3)
    st.stage("ramp").enabled = True
    check("rampe activable", grade.get_control("ramp.enabled") == 1.0)

    section("tailles relatives")
    ntg = grade.tree()
    check("noeud global tailles", "CYM_RelativeSizes" in ntg.nodes)
    rel_nodes = [n for n in ntg.nodes if n.name.endswith("Rel")]
    check("resolveurs relatifs poses", len(rel_nodes) >= 6, str(len(rel_nodes)))
    check("type des resolveurs",
          all(n.bl_idname == "CompositorNodeRelativeToPixel" for n in rel_nodes))
    check("resolveurs branches",
          all(any(o.is_linked for o in n.outputs) for n in rel_nodes))
    st.relative_sizes = True
    check("bascule relative", grade.get_global("CYM_RelativeSizes") == 1.0)
    st.relative_sizes = False
    check("retour absolu", grade.get_global("CYM_RelativeSizes") == 0.0)

    section("masques")
    check("noeud de masque", "CYM_Matte" in ntg.nodes)
    for src in ("CRYPTO_OBJECT", "CRYPTO_MATERIAL"):
        check("cryptomatte " + src, "CYM_Crypto_" + src in ntg.nodes)
    for src in ("INDEX_OBJECT", "INDEX_MATERIAL"):
        check("idmask " + src, "CYM_IdMask_" + src in ntg.nodes)
    missing_gates = [k for k in params.STAGE_KEYS
                     if "CYM_Masked_" + k not in ntg.nodes]
    check("interrupteur de masque par etage", not missing_gates, str(missing_gates))
    for src, _key in params.MASK_SOURCES:
        st.mask_source = src
        idx = params.MASK_SOURCE_INDEX[src]
        if abs(grade.get_global("CYM_MaskSource") - idx) > 1e-4:
            check("source " + src, False)
            break
    else:
        check("les %d sources se selectionnent" % len(params.MASK_SOURCES), True)
    st.mask_source = "CRYPTO_OBJECT"
    st.mask_id = obj.name
    node = ntg.nodes.get("CYM_Crypto_CRYPTO_OBJECT")
    check("nom transmis au cryptomatte", node.matte_id == obj.name, node.matte_id)
    st.mask_index = 7
    check("index transmis", grade.get_global("CYM_MaskIndex") == 7.0)
    st.mask_invert = True
    check("inversion transmise", grade.get_global("CYM_MaskInvert") == 1.0)
    st.mask_invert = False
    st.stage("fog").masked = True
    check("etage restreint", grade.get_control("fog.masked") == 1.0)
    vl = scene.view_layers[0]
    check("passes de masque actives",
          vl.use_pass_object_index and vl.use_pass_cryptomatte_object)

    section("apercu dans la vue")
    st.viewport_preview = "CAMERA"
    check("propriete apercu", st.viewport_preview == "CAMERA")
    st.viewport_preview = "DISABLED"

    section("nouveaux operateurs")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    check("ramp_preset", bpy.ops.cym.ramp_preset(preset="riso_blue_red") == {"FINISHED"})
    st.mask_source = "INDEX_OBJECT"
    st.mask_index = 3
    check("mask_from_selection", bpy.ops.cym.mask_from_selection() == {"FINISHED"})
    check("index pose sur l'objet", obj.pass_index == 3, str(obj.pass_index))
    st.mask_source = "CRYPTO_OBJECT"
    bpy.ops.cym.mask_from_selection()
    check("noms poses", st.mask_id == obj.name, st.mask_id)
    check("viewport_preview", bpy.ops.cym.viewport_preview() == {"FINISHED"})
    st.viewport_preview = "DISABLED"

    section("reconstruction avec les nouveautes")
    grade.build_grade(values=properties.collect(scene))
    ntg = grade.tree()
    check("masque encore la", "CYM_Matte" in ntg.nodes)
    check("rampe encore la", grade.ramp_node() is not None)
    unlinked2 = [n.name for n in ntg.nodes
                 if n.bl_idname not in ("NodeGroupOutput", "NodeFrame")
                 and n.outputs and not any(o.is_linked for o in n.outputs)]
    check("aucun orphelin apres reconstruction", not unlinked2, str(unlinked2))
    properties.push_all(scene)
    check("push_all avec globaux", True)

    section("rendu")
    if not gpu_available():
        skip("rendu complet avec l'etage", "pas de contexte GPU sur cette machine")
    else:
        scene.render.resolution_x = 160
        scene.render.resolution_y = 120
        scene.render.filepath = os.path.join(os.environ.get("TEMP", "."), "ca_test_render")
        scene.render.image_settings.file_format = "PNG"
        scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [
            i.identifier for i in scene.bl_rna.properties["render"].fixed_type.
            bl_rna.properties["engine"].enum_items] else scene.render.engine
        bpy.ops.render.render(write_still=True)
        out = scene.render.filepath + ".png"
        check("rendu complet avec l'etage", os.path.isfile(out) and os.path.getsize(out) > 0,
              "%s octets" % (os.path.getsize(out) if os.path.isfile(out) else 0))

    section("i18n")
    from cymatics import i18n
    st.language = "fr"
    check("francais", i18n.t("panel.grade") == "Etalonnage image", i18n.t("panel.grade"))
    st.language = "en"
    check("anglais", i18n.t("panel.grade") == "Image Grade", i18n.t("panel.grade"))
    st.language = "auto"
    check("dictionnaire de traduction", len(i18n.build_translations_dict()) >= 1)

    section("unregister")
    cymatics.unregister()
    check("unregister", not hasattr(bpy.types.Scene, "cym_settings"))

except Exception:
    traceback.print_exc()
    FAIL.append("exception")

print("\n" + "=" * 50)
if FAIL:
    print("ECHECS (%d): %s" % (len(FAIL), ", ".join(FAIL)))
else:
    print("TOUT PASSE")
print("=" * 50)
sys.stdout.flush()
os._exit(1 if FAIL else 0)
