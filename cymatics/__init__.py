# -*- coding: utf-8 -*-
"""Cymatics - direction artistique stylisee pour Blender.

Deux etages complementaires, et c'est la combinaison qui fait le rendu:

  - un shader de surface par materiau, qui decide comment la lumiere lit sur
    le volume en conservant les textures existantes
  - un etage compositing sur l'image entiere: filtre peinture, ligne de
    contour, perspective atmospherique, etalonnage en trois zones, halo,
    optique, vignettage, grain, toile, nettete

Panneau: vue 3D, barre laterale N, onglet Cymatics.

Organisation des modules:

    params.py       table declarative des reglages, source unique de verite
    shader.py       node group de surface, presets de palette et de matiere
    grade.py        construction du graphe de compositing
    sky.py          ciel, corps celestes, lampe assortie, projection au sol
    camera.py       mise en place de plan, en valeurs de photographe
    engines.py      modes qui imitent le rendu d'un moteur de jeu
    properties.py   proprietes de scene fabriquees depuis la table
    operators.py    actions, calages automatiques, presets sur disque
    panels.py       interface, sous panneaux fabriques depuis la table
    i18n.py         locales et pont vers les traductions de Blender
"""

bl_info = {
    "name": "Cymatics",
    "author": "infinition",
    "version": (1, 0, 0),
    "blender": (5, 0, 0),
    "location": "View3D > Sidebar > Cymatics",
    "description": "Stylized concept art direction: NPR surface shader, "
                   "fourteen stage compositing chain, sky and camera",
    "category": "Material",
}

import bpy
from bpy.app.handlers import persistent

from . import (camera, engines, grade, i18n, operators, panels,
               params, properties, shader, sky)

_MODULES = (params, i18n, shader, grade, sky, camera, engines,
            properties, operators, panels)


def _reload():
    """Recharge les modules dans l'ordre des dependances.

    Utile pendant le developpement: params ne depend de rien, panels depend
    de tout. Recharger dans le desordre laisse des classes orphelines.
    """
    import importlib
    for mod in _MODULES:
        importlib.reload(mod)


@persistent
def _on_load(_dummy):
    """A l'ouverture d'un fichier, aligner les curseurs sur le graphe.

    Sans cela le panneau afficherait les valeurs par defaut alors que le
    groupe enregistre dans le fichier en contient d'autres, et le premier
    curseur touche ecraserait le reglage voulu.
    """
    i18n.clear_cache()
    for scene in bpy.data.scenes:
        if getattr(scene, "cym_settings", None) is None:
            continue
        try:
            properties.sync_from_grade(scene)
        except (AttributeError, TypeError):
            continue


def register():
    i18n.register()
    properties.register()
    operators.register()
    panels.register()
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)


def unregister():
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    panels.unregister()
    operators.unregister()
    properties.unregister()
    i18n.unregister()
