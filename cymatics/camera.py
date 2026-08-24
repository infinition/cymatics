# -*- coding: utf-8 -*-
"""
CA Camera - mise en place de plan, en valeurs de photographe.

Une focale et une ouverture disent plus qu'un reglage de champ de vision:
85 mm a f/2 est un portrait, 24 mm a f/8 est un plan large de decor. Les
presets d'ici sont ecrits dans ces termes, et posent en une fois la focale,
le capteur, l'ouverture, la mise au point et le format de sortie.

Rien n'est stocke en double: les valeurs vivent sur la camera de Blender,
la ou Blender les attend. Le panneau les affiche directement.

Usage en script:

    from cymatics import camera
    camera.apply_camera("portrait_85")
    camera.frame_selection(margin=1.15)
    camera.focus_on(bpy.context.active_object)
"""

import math

import bpy

CAMERA_OBJECT = "CYM_Camera"

# Presets. sensor et lens sont en millimetres, f_stop est une ouverture
# reelle. ratio, quand il est pose, change le format de sortie: un plan
# large de decor et un cinemascope ne se cadrent pas pareil.
CAMERAS = {
    "portrait_85": {
        "lens": 85.0, "sensor": 36.0, "f_stop": 2.0, "dof": True,
        "shift_y": 0.02, "clip_start": 0.05, "clip_end": 400.0,
    },
    "hero_50": {
        "lens": 50.0, "sensor": 36.0, "f_stop": 2.8, "dof": True,
        "shift_y": 0.0, "clip_start": 0.05, "clip_end": 800.0,
    },
    "story_35": {
        "lens": 35.0, "sensor": 36.0, "f_stop": 4.0, "dof": True,
        "shift_y": 0.0, "clip_start": 0.05, "clip_end": 2000.0,
    },
    "environment_24": {
        "lens": 24.0, "sensor": 36.0, "f_stop": 8.0, "dof": False,
        "shift_y": 0.0, "clip_start": 0.1, "clip_end": 8000.0,
    },
    "vista_18": {
        "lens": 18.0, "sensor": 36.0, "f_stop": 11.0, "dof": False,
        "shift_y": 0.0, "clip_start": 0.1, "clip_end": 20000.0,
    },
    # Longue focale: elle ecrase les plans les uns sur les autres, ce qui
    # est le moyen le plus simple de faire lire une profondeur de decor.
    "compression_135": {
        "lens": 135.0, "sensor": 36.0, "f_stop": 2.8, "dof": True,
        "shift_y": 0.0, "clip_start": 0.1, "clip_end": 4000.0,
    },
    "cinema_40": {
        "lens": 40.0, "sensor": 36.0, "f_stop": 2.8, "dof": True,
        "shift_y": 0.0, "clip_start": 0.05, "clip_end": 4000.0,
        "ratio": 2.39,
    },
    # Vue de jeu par dessus l'epaule: focale courte, tout net.
    "game_third_person": {
        "lens": 28.0, "sensor": 36.0, "f_stop": 8.0, "dof": False,
        "shift_y": 0.04, "clip_start": 0.05, "clip_end": 4000.0,
    },
    # Isometrique vraie: orthographique, 45 degres d'azimut et l'angle de
    # 35.264 degres qui rend les trois axes de meme longueur a l'ecran.
    "isometric": {
        "lens": 50.0, "sensor": 36.0, "f_stop": 8.0, "dof": False,
        "ortho": True, "ortho_scale": 20.0,
        "clip_start": -1000.0, "clip_end": 4000.0,
    },
}

CAMERA_KEYS = tuple(CAMERAS)

ISO_ELEVATION = math.radians(35.264)
ISO_AZIMUTH = math.radians(45.0)


def get_camera(create=True):
    """Camera de la scene, creee si besoin."""
    scene = bpy.context.scene
    cam = scene.camera
    if cam is not None and cam.type == "CAMERA":
        return cam
    if not create:
        return None
    obj = bpy.data.objects.get(CAMERA_OBJECT)
    if obj is None or obj.type != "CAMERA":
        data = bpy.data.cameras.new(CAMERA_OBJECT + "Data")
        obj = bpy.data.objects.new(CAMERA_OBJECT, data)
        scene.collection.objects.link(obj)
        obj.location = (0.0, -8.0, 1.7)
        obj.rotation_euler = (math.radians(87.0), 0.0, 0.0)
    elif obj.name not in scene.collection.all_objects:
        scene.collection.objects.link(obj)
    scene.camera = obj
    return obj


def apply_camera(preset, cam=None, set_ratio=True):
    """Pose un preset sur la camera. Renvoie la camera touchee."""
    spec = CAMERAS.get(preset)
    if not spec:
        return None
    cam = cam or get_camera()
    if cam is None:
        return None
    data = cam.data

    data.type = "ORTHO" if spec.get("ortho") else "PERSP"
    if spec.get("ortho"):
        data.ortho_scale = spec.get("ortho_scale", 20.0)
    data.sensor_fit = "HORIZONTAL"
    data.sensor_width = spec.get("sensor", 36.0)
    data.lens = spec.get("lens", 50.0)
    data.shift_y = spec.get("shift_y", 0.0)
    data.clip_start = max(0.001, spec.get("clip_start", 0.1))
    data.clip_end = spec.get("clip_end", 1000.0)

    dof = data.dof
    dof.use_dof = bool(spec.get("dof", False))
    dof.aperture_fstop = spec.get("f_stop", 2.8)

    if set_ratio and "ratio" in spec:
        _set_ratio(spec["ratio"])
    if preset == "isometric":
        place_isometric(cam)
    return cam


def _set_ratio(ratio):
    """Change la hauteur de sortie pour atteindre un format donne."""
    render = bpy.context.scene.render
    render.resolution_y = max(1, int(round(render.resolution_x / ratio)))
    render.pixel_aspect_x = 1.0
    render.pixel_aspect_y = 1.0


def focus_on(target, cam=None):
    """Met au point sur un objet, et garde le lien.

    Le lien vaut mieux qu'une distance: l'objet bouge, la mise au point
    suit, ce qui est exactement ce qu'on veut sur un plan anime.
    """
    cam = cam or get_camera()
    if cam is None or target is None:
        return None
    cam.data.dof.use_dof = True
    cam.data.dof.focus_object = target
    return cam


def focus_distance(distance, cam=None):
    cam = cam or get_camera()
    if cam is None:
        return None
    cam.data.dof.use_dof = True
    cam.data.dof.focus_object = None
    cam.data.dof.focus_distance = float(distance)
    return cam


def place_isometric(cam=None, distance=None):
    """Place la camera sur l'angle isometrique standard."""
    cam = cam or get_camera()
    if cam is None:
        return None
    if distance is None:
        distance = max(20.0, cam.data.ortho_scale)
    cam.rotation_euler = (math.pi / 2.0 - ISO_ELEVATION, 0.0,
                          ISO_AZIMUTH + math.pi / 2.0)
    direction = (math.cos(ISO_ELEVATION) * math.cos(ISO_AZIMUTH),
                 math.cos(ISO_ELEVATION) * math.sin(ISO_AZIMUTH),
                 math.sin(ISO_ELEVATION))
    cam.location = tuple(d * distance for d in direction)
    return cam


def _scene_bounds(objects):
    """Boite englobante des objets donnes, en coordonnees monde."""
    from mathutils import Vector

    lo = hi = None
    for obj in objects:
        if not hasattr(obj, "bound_box"):
            continue
        mw = obj.matrix_world
        for corner in obj.bound_box:
            p = mw @ Vector(corner)
            lo = p.copy() if lo is None else Vector(
                (min(lo.x, p.x), min(lo.y, p.y), min(lo.z, p.z)))
            hi = p.copy() if hi is None else Vector(
                (max(hi.x, p.x), max(hi.y, p.y), max(hi.z, p.z)))
    if lo is None:
        return None
    return lo, hi


def frame_selection(objects=None, cam=None, margin=1.25, elevation=None,
                    azimuth=None):
    """Cadre les objets donnes sans changer la focale.

    On garde la focale et on recule: c'est la difference entre cadrer et
    zoomer. Changer la focale changerait la perspective, donc le plan.
    """
    from mathutils import Vector

    cam = cam or get_camera()
    objects = objects or [o for o in bpy.context.selected_objects
                          if not o.name.startswith("CYM_P_")]
    if cam is None or not objects:
        return None
    bounds = _scene_bounds(objects)
    if bounds is None:
        return None
    lo, hi = bounds
    center = (lo + hi) * 0.5
    radius = max((hi - lo).length * 0.5, 1e-3)

    data = cam.data
    if data.type == "ORTHO":
        data.ortho_scale = radius * 2.0 * margin
    # Demi angle de champ le plus etroit des deux axes: c'est lui qui
    # decide du recul necessaire.
    render = bpy.context.scene.render
    aspect = max(1e-3, render.resolution_x / max(1, render.resolution_y))
    half_x = math.atan(0.5 * data.sensor_width / max(1e-4, data.lens))
    half_y = math.atan(math.tan(half_x) / aspect)
    half = min(half_x, half_y)
    distance = radius * margin / max(1e-4, math.sin(half))

    if elevation is None or azimuth is None:
        # Sans angle demande, on garde l'orientation courante et on se
        # contente de reculer sur l'axe de visee.
        forward = cam.matrix_world.to_quaternion() @ Vector((0.0, 0.0, -1.0))
        cam.location = center - forward * distance
        return cam

    direction = Vector((math.cos(elevation) * math.cos(azimuth),
                        math.cos(elevation) * math.sin(azimuth),
                        math.sin(elevation)))
    cam.location = center + direction * distance
    cam.rotation_euler = (math.pi / 2.0 - elevation, 0.0,
                          azimuth + math.pi / 2.0)
    return cam


def set_guides(cam=None, thirds=False, center=False, golden=False,
               diagonal=False):
    """Reperes de composition dessines dans la vue camera."""
    cam = cam or get_camera(create=False)
    if cam is None:
        return None
    data = cam.data
    for attr, value in (("show_composition_thirds", thirds),
                        ("show_composition_center", center),
                        ("show_composition_center_diagonal", diagonal),
                        ("show_composition_golden", golden)):
        if hasattr(data, attr):
            setattr(data, attr, bool(value))
    return cam


def passepartout(amount=0.92, cam=None):
    """Assombrit le hors champ, pour juger le cadre et non l'ecran.

    La dose vient en premier: c'est le seul argument qu'on passe en
    pratique, et l'avoir en second invitait a passer un nombre la ou une
    camera etait attendue.
    """
    cam = cam or get_camera(create=False)
    if cam is None:
        return None
    cam.data.show_passepartout = amount > 0.0
    cam.data.passepartout_alpha = float(amount)
    return cam
