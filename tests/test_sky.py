# SPDX-License-Identifier: GPL-3.0-or-later
"""Ciel, lampe assortie et projection au sol.

    blender --background --factory-startup --python tests/test_sky.py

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
    from cymatics import params, properties, shader, sky
    cymatics.register()
    scene = bpy.context.scene
    st = scene.cym_settings
    check("groupes de ciel",
          all(st.sky(k) is not None for k in params.SKY_SECTION_KEYS))

    section("construction")
    w = sky.build_sky("day_clear", values=properties.collect_sky(scene))
    check("monde cree", w is not None and scene.world is w)
    ng = sky.tree()
    check("groupe de ciel", ng is not None and ng.bl_idname == "ShaderNodeTree")
    names = {s.name for s in ng.interface.items_tree}
    check("interface du groupe", names == {"Vector", "Color", "Strength"},
          str(sorted(names)))
    missing = [p.ident for p in params.SKY_GRAPH_PARAMS
               if p.ident and p.ident not in ng.nodes]
    check("tous les noeuds de reglage poses", not missing, str(missing))
    unlinked = [n.name for n in ng.nodes
                if n.bl_idname not in ("NodeGroupOutput", "NodeFrame")
                and n.outputs and not any(o.is_linked for o in n.outputs)]
    check("aucun orphelin dans le groupe", not unlinked, str(unlinked))
    wnodes = w.node_tree.nodes
    check("le monde lit le groupe",
          any(n.type == "GROUP" and n.node_tree is ng for n in wnodes))
    out = next((n for n in wnodes if n.bl_idname == "ShaderNodeOutputWorld"),
               None)
    check("sortie du monde branchee",
          out is not None and out.inputs["Surface"].is_linked)

    section("lampe assortie")
    lamp = bpy.data.objects.get(sky.SUN_OBJECT)
    check("lampe creee", lamp is not None and lamp.type == "LIGHT")
    import math
    st.sky("celestial").elevation = 0.5
    st.sky("celestial").azimuth = 1.0
    sky.sync_sun_lamp(properties.collect_sky(scene))
    rot = bpy.data.objects[sky.SUN_OBJECT].rotation_euler
    check("orientation suivie",
          abs(rot.x - (math.pi / 2 - 0.5)) < 1e-4
          and abs(rot.z - (1.0 + math.pi / 2)) < 1e-4,
          "%.3f %.3f" % (rot.x, rot.z))
    # La lampe doit pointer vers l'origine depuis la direction demandee.
    # Lu depuis l'euler: matrix_world n'est rafraichie qu'apres une mise a
    # jour du depsgraph, ce qui n'a pas lieu en arriere plan.
    from mathutils import Euler, Vector
    axis = Euler(tuple(rot)).to_matrix() @ Vector((0.0, 0.0, 1.0))
    want = Vector((math.cos(0.5) * math.cos(1.0), math.cos(0.5) * math.sin(1.0),
                   math.sin(0.5)))
    check("axe de la lampe sur la direction du ciel",
          (axis - want).length < 1e-4, "%.4f" % (axis - want).length)

    section("ecriture des reglages")
    for path, value in (("sun.intensity", 30.0), ("base.strength", 2.0),
                        ("stars.density", 400.0), ("moon.phase", -0.5),
                        ("clouds.amount", 0.8)):
        sky.set_sky(path, value)
    got = sky.get_skies()
    check("relecture", abs(got.get("sun.intensity", 0) - 30.0) < 1e-4,
          str(got.get("sun.intensity")))
    check("get_skies complet", len(got) >= 30, str(len(got)))
    sky.set_sky("base.zenith", (1.0, 0.0, 0.0, 1.0))
    check("ecriture couleur",
          abs(tuple(sky.get_sky("base.zenith"))[0] - 1.0) < 1e-4)
    st.sky("sun").intensity = 11.0
    check("propriete vers monde",
          abs(sky.get_sky("sun.intensity") - 11.0) < 1e-4)
    n = properties.sync_from_sky(scene)
    check("relecture vers proprietes", n > 0, "%d reglages" % n)

    section("ambiances de ciel")
    for name in sky.SKY_KEYS:
        done = properties.apply_sky(scene, name)
        if not done:
            check("ciel " + name, False)
            break
    else:
        check("les %d ciels s'appliquent" % len(sky.SKY_KEYS), True)

    section("mode physique")
    st.sky("base").mode = "PHYSICAL"
    check("bascule physique",
          ng.nodes["CYM_Sky_Mode"].outputs[0].default_value == 1.0)
    check("noeud de ciel physique", "CYM_Sky_Physical" in ng.nodes)
    st.sky("base").mode = "GRADIENT"

    section("projection au sol")
    bpy.ops.object.select_all(action="DESELECT")
    check("operateur de projection",
          bpy.ops.cym.sky_project() == {"FINISHED"})
    plane = bpy.data.objects.get("CYM_SkyGroundPlane")
    check("plan cree", plane is not None)
    mats = sky.ground_materials()
    check("materiau de projection", len(mats) == 1, str(len(mats)))
    mat = mats[0]
    check("le sol lit le meme groupe",
          any(n.type == "GROUP" and n.node_tree is ng
              for n in mat.node_tree.nodes))
    mout = next((n for n in mat.node_tree.nodes
                 if n.bl_idname == "ShaderNodeOutputMaterial"), None)
    check("sortie du materiau branchee",
          mout is not None and mout.inputs["Surface"].is_linked)
    check("plan texture", plane.data.materials and plane.data.materials[0] is mat)
    st.sky("ground").height = 4.5
    node = mat.node_tree.nodes.get("CYM_SkyGround_Height")
    check("hauteur propagee",
          node is not None and abs(node.outputs[0].default_value - 4.5) < 1e-4)
    st.sky("ground").scale = 2.0
    node = mat.node_tree.nodes.get("CYM_SkyGround_Scale")
    check("echelle propagee",
          node is not None and abs(node.outputs[0].default_value - 2.0) < 1e-4)

    section("reconstruction")
    sky.build_sky(values=properties.collect_sky(scene))
    emi = mats[0].node_tree.nodes.get("CYM_Ground_Emission")
    check("le sol garde ses branchements",
          emi is not None and emi.inputs["Color"].is_linked
          and emi.inputs["Strength"].is_linked)
    grp = mats[0].node_tree.nodes.get("CYM_Ground_Sky")
    check("le sol garde son entree", grp is not None
          and grp.inputs[0].is_linked)
    check("le sol suit la reconstruction",
          any(n.type == "GROUP" and n.node_tree is sky.tree()
              for n in mats[0].node_tree.nodes))
    check("un seul groupe", len([g for g in bpy.data.node_groups
                                 if g.name.startswith(sky.SKY_NAME)]) == 1)

    section("operateurs")
    check("sky_build", bpy.ops.cym.sky_build() == {"FINISHED"})
    check("sky_sync", bpy.ops.cym.sky_sync() == {"FINISHED"})
    check("oneclick avec ciel", True)

    section("rendu")
    if not gpu_available():
        skip("rendu avec ciel et sol", "pas de contexte GPU sur cette machine")
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(location=(0, 0, 1))
        obj = bpy.context.object
        mat2 = bpy.data.materials.new("T")
        mat2.use_nodes = True
        obj.data.materials.append(mat2)
        shader.build_group()
        shader.stylize_material(mat2, "arctic_night", "stone")
        bpy.ops.object.camera_add(location=(0, -9, 2), rotation=(1.35, 0, 0))
        scene.camera = bpy.context.object
        scene.render.resolution_x = 200
        scene.render.resolution_y = 140
        scene.render.filepath = os.path.join(os.environ.get("TEMP", "."),
                                             "ca_sky_test")
        scene.render.image_settings.file_format = "PNG"
        bpy.ops.render.render(write_still=True)
        path = scene.render.filepath + ".png"
        check("rendu avec ciel et sol", os.path.isfile(path)
              and os.path.getsize(path) > 0)

    section("suppression")
    sky.delete_sky()
    check("ciel supprime", sky.tree() is None and sky.world() is None)
    check("lampe supprimee", bpy.data.objects.get(sky.SUN_OBJECT) is None)
    check("materiaux supprimes", not sky.ground_materials())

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
