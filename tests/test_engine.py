# SPDX-License-Identifier: GPL-3.0-or-later
"""Modes moteur et mise en place de camera.

    blender --background --factory-startup --python tests/test_engine.py

Sort en code non nul des la premiere rupture, donc utilisable en CI.
"""

import math
import os
import sys
import traceback

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import bpy  # noqa: E402

FAIL = []


def check(label, cond, detail=""):
    print(("  OK   " if cond else "  FAIL ") + label
          + (" | " + detail if detail else ""))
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
    section("register")
    import cymatics
    from cymatics import camera, engines, grade, shader, sky
    cymatics.register()
    scene = bpy.context.scene
    st = scene.cym_settings

    section("coherence des modes")
    for name in engines.ENGINE_KEYS:
        data = engines.spec(name)
        ok = (data["palette"] in shader.PRESETS
              and data["surface"] in shader.SURFACES
              and data["look"] in grade.GRADES
              and data["sky"] in sky.SKIES
              and data.get("camera") in camera.CAMERAS)
        if not ok:
            check("mode " + name, False, str(data))
            break
    else:
        check("les %d modes pointent sur des presets existants"
              % len(engines.ENGINE_KEYS), True)
    check("is_available", all(engines.is_available(k)
                              for k in engines.ENGINE_KEYS))

    section("application d'un mode")
    bpy.ops.mesh.primitive_uv_sphere_add()
    obj = bpy.context.object
    mat = bpy.data.materials.new("M")
    mat.use_nodes = True
    obj.data.materials.append(mat)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    st.engine = "wow_ingame"
    check("engine_apply", bpy.ops.cym.engine_apply() == {"FINISHED"})
    check("palette posee", st.palette == "wow_classic", st.palette)
    check("matiere posee", st.surface == "wow_prop", st.surface)
    check("ambiance posee", st.look == "wow_ingame", st.look)
    check("ciel construit", sky.world() is not None)
    check("etage image construit", grade.tree() is not None)
    check("camera posee", scene.camera is not None)

    node = shader._group_node_of(mat)
    check("groupe sur le materiau", node is not None)
    if node is not None:
        spec_strength = node.inputs["Spec Strength"].default_value
        paint = node.inputs["Paint Amount"].default_value
        ambient = node.inputs["Ambient Strength"].default_value
        check("aucun speculaire", abs(spec_strength) < 1e-6,
              str(spec_strength))
        check("aucune couche peinture", abs(paint) < 1e-6, str(paint))
        check("ambiante haute", ambient > 0.5, str(ambient))
    check("filtre peinture coupe de l'image",
          grade.get_control("paint.enabled") == 0.0)

    for name in engines.ENGINE_KEYS:
        st.engine = name
        if bpy.ops.cym.engine_apply() != {"FINISHED"}:
            check("mode " + name, False)
            break
    else:
        check("les %d modes s'appliquent" % len(engines.ENGINE_KEYS), True)

    section("camera")
    for name in camera.CAMERA_KEYS:
        cam = camera.apply_camera(name)
        if cam is None:
            check("preset " + name, False)
            break
    else:
        check("les %d presets de camera s'appliquent" % len(camera.CAMERA_KEYS),
              True)

    cam = camera.apply_camera("portrait_85")
    check("focale posee", abs(cam.data.lens - 85.0) < 1e-4, str(cam.data.lens))
    check("ouverture posee", abs(cam.data.dof.aperture_fstop - 2.0) < 1e-4)
    check("profondeur de champ active", cam.data.dof.use_dof)

    camera.apply_camera("cinema_40")
    ratio = scene.render.resolution_x / scene.render.resolution_y
    check("format cinema", abs(ratio - 2.39) < 0.02, "%.3f" % ratio)

    cam = camera.apply_camera("isometric")
    check("camera orthographique", cam.data.type == "ORTHO")
    check("angle isometrique",
          abs(cam.rotation_euler.x - (math.pi / 2 - camera.ISO_ELEVATION))
          < 1e-4)

    camera.apply_camera("hero_50")
    before = cam.data.lens
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    check("camera_frame", bpy.ops.cym.camera_frame(angle="KEEP") == {"FINISHED"})
    check("focale inchangee au cadrage", abs(cam.data.lens - before) < 1e-4)
    check("cadrage trois quarts",
          bpy.ops.cym.camera_frame(angle="THREE_QUARTER") == {"FINISHED"})
    from mathutils import Vector
    d = (Vector(cam.location) - Vector(obj.location)).length
    check("camera reculee du sujet", d > 1.0, "%.2f m" % d)

    check("camera_focus", bpy.ops.cym.camera_focus() == {"FINISHED"})
    check("mise au point liee", cam.data.dof.focus_object is obj)
    check("camera_preset", bpy.ops.cym.camera_preset() == {"FINISHED"})

    camera.set_guides(thirds=True)
    check("reperes de composition", cam.data.show_composition_thirds)
    camera.passepartout(0.9)
    check("hors champ assombri", cam.data.show_passepartout)

    section("rendu du mode")
    if not gpu_available():
        skip("rendu du mode moteur", "pas de contexte GPU sur cette machine")
    else:
        scene.render.resolution_x = 200
        scene.render.resolution_y = 140
        scene.render.filepath = os.path.join(os.environ.get("TEMP", "."),
                                             "ca_engine_test")
        scene.render.image_settings.file_format = "PNG"
        st.engine = "wow_ingame"
        bpy.ops.cym.engine_apply()
        bpy.ops.render.render(write_still=True)
        path = scene.render.filepath + ".png"
        check("rendu du mode moteur",
              os.path.isfile(path) and os.path.getsize(path) > 0)

        cymatics.unregister()

except Exception:
    traceback.print_exc()
    FAIL.append("exception")

print("\n" + "=" * 50)
print("ECHECS (%d): %s" % (len(FAIL), ", ".join(FAIL)) if FAIL
      else "TOUT PASSE")
print("=" * 50)
sys.stdout.flush()
os._exit(1 if FAIL else 0)
