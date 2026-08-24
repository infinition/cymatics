# -*- coding: utf-8 -*-
"""
CA Stylized Kit - systeme de shading NPR pour concept art stylise (EEVEE).
Cible: Blender 4.2+ / 5.x, moteur EEVEE.

Un seul node group, CYM_Surface, porte l'identite visuelle. Tous les
materiaux passent par lui, ce qui garantit qu'un rocher, une peau et un
metal reagissent a la lumiere avec la meme grammaire.

Il ne remplace pas les textures. Il remplace la facon dont la lumiere les
lit:

  1. le terme diffus passe par un Shader to RGB, normalise en Reinhard puis
     seuille, ce qui donne un masque lumiere / ombre controlable
  2. la zone eclairee est teintee, la zone d'ombre assombrie en courbe puis
     deplacee en teinte en mode COLOR. Un simple multiply neutraliserait la
     couleur au lieu de la deplacer
  3. deux termes d'ambiance hemispheriques, ciel en haut, rebond en bas
  4. rim de silhouette, speculaire seuille, assombrissement des creux,
     hachures d'ombre et variation procedurale facon touche de brosse

Usage en script:
    import ca_stylized_kit as ck
    ck.install()
    mat = ck.make_material("Rock", preset="jade_dusk")
    ck.stylize_material(bpy.data.materials["MonMat"])
"""

import bpy

from .i18n import t

GROUP_NAME = "CYM_Surface"

# ---------------------------------------------------------------- constantes

# Index de sockets pour ShaderNodeMix (noeud multi type)
MIX_FAC = 0
MIX_A_F, MIX_B_F = 2, 3      # data_type FLOAT
MIX_A_C, MIX_B_C = 6, 7      # data_type RGBA
MIX_OUT_F, MIX_OUT_C = 0, 2

# Index de sockets pour ShaderNodeMapRange
MR_VALUE, MR_FROM_MIN, MR_FROM_MAX, MR_TO_MIN, MR_TO_MAX = 0, 1, 2, 3, 4


# ------------------------------------------------------- helpers bas niveau

def _mix_c(ng, blend="MIX", fac=1.0, x=0, y=0, label=""):
    n = ng.nodes.new("ShaderNodeMix")
    n.data_type = "RGBA"
    n.blend_type = blend
    n.clamp_factor = True
    n.inputs[MIX_FAC].default_value = fac
    n.location = (x, y)
    n.label = label
    return n


def _mix_f(ng, fac=0.5, x=0, y=0, label=""):
    n = ng.nodes.new("ShaderNodeMix")
    n.data_type = "FLOAT"
    n.blend_type = "MIX"
    n.clamp_factor = True
    n.inputs[MIX_FAC].default_value = fac
    n.location = (x, y)
    n.label = label
    return n


def _math(ng, op, a=None, b=None, x=0, y=0, label=""):
    n = ng.nodes.new("ShaderNodeMath")
    n.operation = op
    if a is not None:
        n.inputs[0].default_value = a
    if b is not None:
        n.inputs[1].default_value = b
    n.location = (x, y)
    n.label = label
    return n


def _range(ng, fmin=0.0, fmax=1.0, tmin=0.0, tmax=1.0, interp="SMOOTHSTEP",
           x=0, y=0, label=""):
    n = ng.nodes.new("ShaderNodeMapRange")
    n.interpolation_type = interp
    n.clamp = True
    n.inputs[MR_FROM_MIN].default_value = fmin
    n.inputs[MR_FROM_MAX].default_value = fmax
    n.inputs[MR_TO_MIN].default_value = tmin
    n.inputs[MR_TO_MAX].default_value = tmax
    n.location = (x, y)
    n.label = label
    return n


def _sock(ng, name, stype, default=None, vmin=None, vmax=None,
          subtype="NONE", desc="", hide_value=False, panel=None):
    s = ng.interface.new_socket(name, in_out="INPUT", socket_type=stype,
                                parent=panel)
    if default is not None:
        s.default_value = default
    if vmin is not None:
        s.min_value = vmin
    if vmax is not None:
        s.max_value = vmax
    if subtype != "NONE" and hasattr(s, "subtype"):
        s.subtype = subtype
    s.description = desc
    s.hide_value = hide_value
    return s


# ------------------------------------------------------------- node group

def _iter_instances():
    """Toutes les instances du groupe posees dans des materiaux."""
    for mat in bpy.data.materials:
        if not mat.use_nodes or not mat.node_tree:
            continue
        for nd in mat.node_tree.nodes:
            if (nd.type == "GROUP" and nd.node_tree
                    and nd.node_tree.name == GROUP_NAME):
                yield mat, nd


def _snapshot_instances():
    """Sauve valeurs et liens des instances avant reconstruction.

    interface.clear() detruit les sockets des instances vivantes: les liens
    sautent et les valeurs se decalent sur les mauvais sockets. Sans ce
    snapshot, reconstruire le groupe casse tous les materiaux du fichier.
    """
    snap = []
    for mat, nd in _iter_instances():
        vals, links_in = {}, {}
        for s in nd.inputs:
            if s.is_linked:
                lk = s.links[0]
                links_in[s.name] = (lk.from_node.name, lk.from_socket.name)
            else:
                v = s.default_value
                try:
                    v = tuple(v)
                except TypeError:
                    pass
                vals[s.name] = v
        outs = [(lk.to_node.name, lk.to_socket.name)
                for s in nd.outputs for lk in s.links]
        snap.append((mat.name, nd.name, vals, links_in, outs))
    return snap


def _restore_instances(snap):
    for mat_name, nd_name, vals, links_in, outs in snap:
        mat = bpy.data.materials.get(mat_name)
        if not mat or not mat.use_nodes or not mat.node_tree:
            continue
        nt = mat.node_tree
        nd = nt.nodes.get(nd_name)
        if nd is None:
            continue
        for key, v in vals.items():
            if key in nd.inputs:
                try:
                    nd.inputs[key].default_value = v
                except Exception:
                    pass
        for key, (from_node, from_sock) in links_in.items():
            src = nt.nodes.get(from_node)
            if src and key in nd.inputs and from_sock in src.outputs:
                nt.links.new(src.outputs[from_sock], nd.inputs[key])
        for to_node, to_sock in outs:
            dst = nt.nodes.get(to_node)
            if dst and to_sock in dst.inputs:
                nt.links.new(nd.outputs[0], dst.inputs[to_sock])


def build_group():
    """Construit ou reconstruit le node group CYM_Surface.

    Les materiaux qui utilisent deja le groupe sont preserves: valeurs et
    branchements sont restitues apres reconstruction.
    """
    ng = bpy.data.node_groups.get(GROUP_NAME)
    snap = _snapshot_instances() if ng is not None else []
    if ng is None:
        ng = bpy.data.node_groups.new(GROUP_NAME, "ShaderNodeTree")
    ng.nodes.clear()
    ng.interface.clear()

    # Les noms de panneau sont traduits: le groupe ouvert au Tab doit se
    # lire dans la meme langue que la barre laterale.
    p_base = ng.interface.new_panel(t("group.base"), default_closed=False)
    p_light = ng.interface.new_panel(t("group.light"), default_closed=False)
    p_amb = ng.interface.new_panel(t("group.ambient"), default_closed=False)
    p_edge = ng.interface.new_panel(t("group.edges"), default_closed=False)
    p_det = ng.interface.new_panel(t("group.details"), default_closed=False)
    p_paint = ng.interface.new_panel(t("group.paint"), default_closed=False)
    p_emit = ng.interface.new_panel(t("group.emission"), default_closed=True)

    ng.interface.new_socket("Shader", in_out="OUTPUT",
                            socket_type="NodeSocketShader")

    _sock(ng, "Base Color", "NodeSocketColor", (0.52, 0.42, 0.34, 1.0),
          desc="Albedo. Branche ta texture ici.", panel=p_base)
    _sock(ng, "Roughness", "NodeSocketFloat", 0.45, 0.0, 1.0, "FACTOR",
          "Rugosite pour le speculaire stylise", panel=p_base)
    _sock(ng, "Alpha", "NodeSocketFloat", 1.0, 0.0, 1.0, "FACTOR",
          "Opacite. Branche ici la sortie Alpha d'une texture pour les "
          "feuillages et les decoupes.", panel=p_base)

    _sock(ng, "Light Tint", "NodeSocketColor", (1.0, 0.84, 0.60, 1.0),
          desc="Teinte des zones eclairees", panel=p_light)
    _sock(ng, "Shadow Tint", "NodeSocketColor", (0.34, 0.42, 0.72, 1.0),
          desc="Teinte des ombres, complementaire de Light Tint",
          panel=p_light)
    _sock(ng, "Light Gain", "NodeSocketFloat", 2.0, 0.02, 20.0, "NONE",
          "Calage sur la puissance de tes lampes. Monte si tout est sombre.",
          panel=p_light)
    _sock(ng, "Light Balance", "NodeSocketFloat", 0.45, 0.02, 0.98, "FACTOR",
          "Position du terminator. Bas = scene lumineuse, haut = clair obscur",
          panel=p_light)
    _sock(ng, "Shadow Depth", "NodeSocketFloat", 0.72, 0.0, 1.0, "FACTOR",
          "Profondeur des ombres", panel=p_light)
    _sock(ng, "Hue Split", "NodeSocketFloat", 0.70, 0.0, 1.0, "FACTOR",
          "Deplacement de teinte ombre froide vers lumiere chaude. "
          "C'est le parametre qui porte l'identite.", panel=p_light)
    _sock(ng, "Terminator Width", "NodeSocketFloat", 0.22, 0.005, 1.0,
          "FACTOR", "Largeur de la transition ombre vers lumiere",
          panel=p_light)
    _sock(ng, "Band Sharpness", "NodeSocketFloat", 0.30, 0.0, 1.0, "FACTOR",
          "0 = degrade peint, 1 = cel shading net", panel=p_light)
    _sock(ng, "Core Light", "NodeSocketFloat", 0.32, 0.0, 1.0, "FACTOR",
          "Bande de pleine lumiere sur les faces frontales", panel=p_light)
    _sock(ng, "Light Wrap", "NodeSocketFloat", 0.12, 0.0, 1.0, "FACTOR",
          "Fait deborder la lumiere au dela du terminator geometrique. "
          "Adoucit les volumes sans deplacer le seuil.", panel=p_light)

    _sock(ng, "Sky Tint", "NodeSocketColor", (0.42, 0.62, 0.95, 1.0),
          desc="Rebond du ciel sur les faces tournees vers le haut",
          panel=p_amb)
    _sock(ng, "Bounce Color", "NodeSocketColor", (0.95, 0.52, 0.28, 1.0),
          desc="Rebond du sol sur les faces tournees vers le bas",
          panel=p_amb)
    _sock(ng, "Ambient Strength", "NodeSocketFloat", 0.28, 0.0, 3.0, "NONE",
          "Intensite ciel plus rebond sol", panel=p_amb)

    _sock(ng, "Rim Color", "NodeSocketColor", (0.62, 0.92, 1.0, 1.0),
          desc="Couleur du contre jour de silhouette", panel=p_edge)
    _sock(ng, "Rim Strength", "NodeSocketFloat", 0.40, 0.0, 5.0, "NONE",
          panel=p_edge)
    _sock(ng, "Rim Width", "NodeSocketFloat", 0.14, 0.01, 1.0, "FACTOR",
          "Epaisseur du lisere de bord", panel=p_edge)
    _sock(ng, "Rim Backlight", "NodeSocketFloat", 0.55, 0.0, 1.0, "FACTOR",
          "Concentre le rim du cote ombre. A zero le lisere fait le tour de "
          "la silhouette, a un il ne sort que sur le contre jour.",
          panel=p_edge)
    _sock(ng, "Spec Color", "NodeSocketColor", (1.0, 0.96, 0.88, 1.0),
          panel=p_edge)
    _sock(ng, "Spec Strength", "NodeSocketFloat", 0.35, 0.0, 5.0, "NONE",
          panel=p_edge)
    _sock(ng, "Spec Sharpness", "NodeSocketFloat", 0.65, 0.0, 1.0, "FACTOR",
          "1 = tache speculaire dure facon peinture", panel=p_edge)

    _sock(ng, "Cavity Tint", "NodeSocketColor", (0.30, 0.17, 0.16, 1.0),
          desc="Couleur des creux", panel=p_det)
    _sock(ng, "Cavity Strength", "NodeSocketFloat", 0.45, 0.0, 1.0, "FACTOR",
          panel=p_det)
    _sock(ng, "Cavity Distance", "NodeSocketFloat", 0.25, 0.0, 20.0,
          "DISTANCE", panel=p_det)
    _sock(ng, "Paint Breakup", "NodeSocketFloat", 0.35, 0.0, 1.0, "FACTOR",
          "Variation de teinte et de valeur facon coup de pinceau",
          panel=p_det)
    _sock(ng, "Breakup Scale", "NodeSocketFloat", 6.0, 0.0, 200.0, "NONE",
          panel=p_det)
    _sock(ng, "Normal", "NodeSocketVector", None, None, None, "NONE",
          "", hide_value=True, panel=p_det)

    _sock(ng, "Paint Amount", "NodeSocketFloat", 0.45, 0.0, 1.0, "FACTOR",
          "Effet peint a la main. Deforme le bord ombre / lumiere et pose "
          "une trame de touches.", panel=p_paint)
    _sock(ng, "Paint Scale", "NodeSocketFloat", 8.0, 0.5, 400.0, "NONE",
          "Frequence des touches. Haut = petites touches.", panel=p_paint)
    _sock(ng, "Stroke Stretch", "NodeSocketFloat", 0.18, 0.02, 1.0, "FACTOR",
          "1 = taches rondes, bas = touches allongees facon coup de brosse",
          panel=p_paint)
    _sock(ng, "Edge Wobble", "NodeSocketFloat", 0.55, 0.0, 2.0, "NONE",
          "Irregularite du terminator. C'est ce qui casse le bord trop "
          "propre du rendu 3D.", panel=p_paint)
    _sock(ng, "Hatch Amount", "NodeSocketFloat", 0.0, 0.0, 1.0, "FACTOR",
          "Hachures dans les ombres, comme au crayon. N'apparaissent que "
          "du cote ombre du terminator.", panel=p_paint)
    _sock(ng, "Hatch Scale", "NodeSocketFloat", 45.0, 1.0, 400.0, "NONE",
          "Densite des hachures. Valeur haute = trait fin et serre.",
          panel=p_paint)
    _sock(ng, "Hatch Angle", "NodeSocketFloat", 0.125, 0.0, 1.0, "FACTOR",
          "Orientation des hachures. Un tour complet sur la course du "
          "curseur.", panel=p_paint)

    _sock(ng, "Emission Color", "NodeSocketColor", (1.0, 0.72, 0.35, 1.0),
          desc="Couleur des parties auto lumineuses", panel=p_emit)
    _sock(ng, "Emission Strength", "NodeSocketFloat", 0.0, 0.0, 20.0, "NONE",
          "Auto illumination ajoutee apres tout le reste. Branche un masque "
          "ici pour n'allumer qu'une zone.", panel=p_emit)

    n = ng.nodes
    gi = n.new("NodeGroupInput")
    gi.location = (-1900, 0)
    go = n.new("NodeGroupOutput")
    go.location = (1900, 0)
    I = gi.outputs

    # ---- 1. albedo: breakup procedural --------------------------------
    coord = n.new("ShaderNodeTexCoord")
    coord.location = (-1700, -700)

    noise = n.new("ShaderNodeTexNoise")
    noise.location = (-1500, -700)
    noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.55
    ng.links.new(coord.outputs["Object"], noise.inputs["Vector"])
    ng.links.new(I["Breakup Scale"], noise.inputs["Scale"])

    n_c = _math(ng, "SUBTRACT", b=0.5, x=-1300, y=-700, label="centre")
    ng.links.new(noise.outputs["Factor"], n_c.inputs[0])

    amt_v = _math(ng, "MULTIPLY", b=0.45, x=-1300, y=-860, label="amp valeur")
    ng.links.new(I["Paint Breakup"], amt_v.inputs[0])
    amt_h = _math(ng, "MULTIPLY", b=0.075, x=-1300, y=-1010, label="amp teinte")
    ng.links.new(I["Paint Breakup"], amt_h.inputs[0])
    amt_s = _math(ng, "MULTIPLY", b=0.55, x=-1300, y=-1160, label="amp satu")
    ng.links.new(I["Paint Breakup"], amt_s.inputs[0])

    v_off = _math(ng, "MULTIPLY_ADD", x=-1120, y=-700, label="value")
    v_off.inputs[2].default_value = 1.0
    ng.links.new(n_c.outputs[0], v_off.inputs[0])
    ng.links.new(amt_v.outputs[0], v_off.inputs[1])

    h_off = _math(ng, "MULTIPLY_ADD", x=-1120, y=-870, label="hue")
    h_off.inputs[2].default_value = 0.5
    ng.links.new(n_c.outputs[0], h_off.inputs[0])
    ng.links.new(amt_h.outputs[0], h_off.inputs[1])

    s_off = _math(ng, "MULTIPLY_ADD", x=-1120, y=-1040, label="sat")
    s_off.inputs[2].default_value = 1.0
    ng.links.new(n_c.outputs[0], s_off.inputs[0])
    ng.links.new(amt_s.outputs[0], s_off.inputs[1])

    hsv = n.new("ShaderNodeHueSaturation")
    hsv.location = (-900, -750)
    hsv.inputs["Factor"].default_value = 1.0
    ng.links.new(h_off.outputs[0], hsv.inputs["Hue"])
    ng.links.new(s_off.outputs[0], hsv.inputs["Saturation"])
    ng.links.new(v_off.outputs[0], hsv.inputs["Value"])
    ng.links.new(I["Base Color"], hsv.inputs["Color"])

    # ---- 2. cavite (AO) -----------------------------------------------
    ao = n.new("ShaderNodeAmbientOcclusion")
    ao.location = (-1500, -380)
    ao.samples = 16
    ao.inside = True
    ao.only_local = False
    ng.links.new(I["Cavity Distance"], ao.inputs["Distance"])
    ng.links.new(I["Normal"], ao.inputs["Normal"])

    ao_inv = _math(ng, "SUBTRACT", a=1.0, x=-1300, y=-380, label="inv AO")
    ng.links.new(ao.outputs["AO"], ao_inv.inputs[1])
    ao_f = _math(ng, "MULTIPLY", x=-1120, y=-380, label="cavite")
    ng.links.new(ao_inv.outputs[0], ao_f.inputs[0])
    ng.links.new(I["Cavity Strength"], ao_f.inputs[1])

    cav_col = _mix_c(ng, "MULTIPLY", 1.0, x=-700, y=-560, label="creux")
    ng.links.new(hsv.outputs["Color"], cav_col.inputs[MIX_A_C])
    ng.links.new(I["Cavity Tint"], cav_col.inputs[MIX_B_C])

    base = _mix_c(ng, "MIX", 0.0, x=-500, y=-450, label="albedo final")
    ng.links.new(ao_f.outputs[0], base.inputs[MIX_FAC])
    ng.links.new(hsv.outputs["Color"], base.inputs[MIX_A_C])
    ng.links.new(cav_col.outputs[MIX_OUT_C], base.inputs[MIX_B_C])
    BASE = base.outputs[MIX_OUT_C]

    # ---- 3. eclairage: Shader to RGB -----------------------------------
    dif = n.new("ShaderNodeBsdfDiffuse")
    dif.location = (-1500, 500)
    dif.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    dif.inputs["Roughness"].default_value = 0.0
    ng.links.new(I["Normal"], dif.inputs["Normal"])

    s2r = n.new("ShaderNodeShaderToRGB")
    s2r.location = (-1300, 500)
    ng.links.new(dif.outputs["BSDF"], s2r.inputs["Shader"])

    lum = n.new("ShaderNodeRGBToBW")
    lum.location = (-1130, 620)
    ng.links.new(s2r.outputs["Color"], lum.inputs["Color"])

    # Normalisation Reinhard: l'intensite brute des lampes est illimitee,
    # on la ramene dans 0..1 pour que les seuils restent valables.
    lg = _math(ng, "MULTIPLY", x=-960, y=620, label="gain")
    ng.links.new(lum.outputs["Val"], lg.inputs[0])
    ng.links.new(I["Light Gain"], lg.inputs[1])
    lg1 = _math(ng, "ADD", b=1.0, x=-960, y=470, label="gain plus 1")
    ng.links.new(lg.outputs[0], lg1.inputs[0])
    L0 = _math(ng, "DIVIDE", x=-790, y=620, label="lumiere normalisee")
    ng.links.new(lg.outputs[0], L0.inputs[0])
    ng.links.new(lg1.outputs[0], L0.inputs[1])

    # Light wrap: (L + w) / (1 + w). La lumiere deborde au dela du
    # terminator geometrique sans que le seuil ait a bouger, ce qui evite de
    # devoir recaler Light Balance a chaque fois qu'on adoucit un volume.
    lw_num = _math(ng, "ADD", x=-620, y=760, label="wrap num")
    ng.links.new(L0.outputs[0], lw_num.inputs[0])
    ng.links.new(I["Light Wrap"], lw_num.inputs[1])
    lw_den = _math(ng, "ADD", a=1.0, x=-620, y=900, label="wrap den")
    ng.links.new(I["Light Wrap"], lw_den.inputs[1])
    L = _math(ng, "DIVIDE", x=-450, y=760, label="lumiere enveloppee")
    ng.links.new(lw_num.outputs[0], L.inputs[0])
    ng.links.new(lw_den.outputs[0], L.inputs[1])

    # ---- 3b. couche peinture ------------------------------------------
    # Un bruit etire dans une direction imite la touche de brosse. On s'en
    # sert deux fois: pour deformer le bord ombre / lumiere, et pour poser
    # une trame de valeur sur les aplats. Le bord irregulier est ce qui
    # distingue un rendu peint d'un rendu 3D propre.
    # Bruit isotrope pour le bord. Un bruit etire sur un axe monde donne des
    # marches rectangulaires vues de face, pas des touches.
    edge_n = n.new("ShaderNodeTexNoise")
    edge_n.location = (-1500, -1700)
    edge_n.inputs["Detail"].default_value = 5.0
    edge_n.inputs["Roughness"].default_value = 0.72
    edge_n.inputs["Distortion"].default_value = 0.20
    ng.links.new(coord.outputs["Object"], edge_n.inputs["Vector"])
    ng.links.new(I["Paint Scale"], edge_n.inputs["Scale"])

    ed_c = _math(ng, "SUBTRACT", b=0.5, x=-1320, y=-1700, label="bord")
    ng.links.new(edge_n.outputs["Factor"], ed_c.inputs[0])

    wob_a = _math(ng, "MULTIPLY", x=-1320, y=-1860, label="ampli bord")
    ng.links.new(I["Paint Amount"], wob_a.inputs[0])
    ng.links.new(I["Edge Wobble"], wob_a.inputs[1])
    wob_s = _math(ng, "MULTIPLY", b=0.30, x=-1140, y=-1860)
    ng.links.new(wob_a.outputs[0], wob_s.inputs[0])

    LP = _math(ng, "MULTIPLY_ADD", x=-790, y=780, label="lumiere peinte")
    ng.links.new(ed_c.outputs[0], LP.inputs[0])
    ng.links.new(wob_s.outputs[0], LP.inputs[1])
    ng.links.new(L.outputs[0], LP.inputs[2])

    # Bruit anisotrope pour la trame de valeur. Applique en multiply doux,
    # l'etirement se lit comme une direction de brosse et non comme un pave.
    stretch = n.new("ShaderNodeCombineXYZ")
    stretch.location = (-1700, -2050)
    stretch.inputs["X"].default_value = 1.0
    stretch.inputs["Z"].default_value = 1.0
    ng.links.new(I["Stroke Stretch"], stretch.inputs["Y"])

    st_vec = n.new("ShaderNodeVectorMath")
    st_vec.operation = "MULTIPLY"
    st_vec.location = (-1520, -2050)
    ng.links.new(coord.outputs["Object"], st_vec.inputs[0])
    ng.links.new(stretch.outputs["Vector"], st_vec.inputs[1])

    st_sc = _math(ng, "MULTIPLY", b=0.55, x=-1520, y=-2230, label="echelle trame")
    ng.links.new(I["Paint Scale"], st_sc.inputs[0])

    br_n = n.new("ShaderNodeTexNoise")
    br_n.location = (-1340, -2050)
    br_n.inputs["Detail"].default_value = 3.0
    br_n.inputs["Roughness"].default_value = 0.55
    br_n.inputs["Distortion"].default_value = 0.30
    ng.links.new(st_vec.outputs["Vector"], br_n.inputs["Vector"])
    ng.links.new(st_sc.outputs[0], br_n.inputs["Scale"])

    br_c = _math(ng, "SUBTRACT", b=0.5, x=-1160, y=-2050, label="touche")
    ng.links.new(br_n.outputs["Factor"], br_c.inputs[0])

    pv_a = _math(ng, "MULTIPLY", b=0.30, x=-1160, y=-2230, label="ampli trame")
    ng.links.new(I["Paint Amount"], pv_a.inputs[0])

    pv = _math(ng, "MULTIPLY_ADD", x=-980, y=-2050, label="trame valeur")
    pv.inputs[2].default_value = 1.0
    ng.links.new(br_c.outputs[0], pv.inputs[0])
    ng.links.new(pv_a.outputs[0], pv.inputs[1])

    hw = _math(ng, "MULTIPLY", b=0.5, x=-960, y=320, label="demi largeur")
    ng.links.new(I["Terminator Width"], hw.inputs[0])
    lo = _math(ng, "SUBTRACT", x=-790, y=320)
    ng.links.new(I["Light Balance"], lo.inputs[0])
    ng.links.new(hw.outputs[0], lo.inputs[1])
    hi = _math(ng, "ADD", x=-790, y=170)
    ng.links.new(I["Light Balance"], hi.inputs[0])
    ng.links.new(hw.outputs[0], hi.inputs[1])

    t_soft = _range(ng, interp="SMOOTHSTEP", x=-600, y=560,
                    label="terminator doux")
    ng.links.new(LP.outputs[0], t_soft.inputs[MR_VALUE])
    ng.links.new(lo.outputs[0], t_soft.inputs[MR_FROM_MIN])
    ng.links.new(hi.outputs[0], t_soft.inputs[MR_FROM_MAX])

    t_hard = _math(ng, "GREATER_THAN", x=-600, y=340, label="cel")
    ng.links.new(LP.outputs[0], t_hard.inputs[0])
    ng.links.new(I["Light Balance"], t_hard.inputs[1])

    t1 = _mix_f(ng, x=-410, y=480, label="masque lumiere")
    ng.links.new(I["Band Sharpness"], t1.inputs[MIX_FAC])
    ng.links.new(t_soft.outputs[0], t1.inputs[MIX_A_F])
    ng.links.new(t_hard.outputs[0], t1.inputs[MIX_B_F])
    T1 = t1.outputs[MIX_OUT_F]

    # Bande de coeur, positionnee relativement au terminator.
    inv_b = _math(ng, "SUBTRACT", a=1.0, x=-960, y=20, label="marge haute")
    ng.links.new(I["Light Balance"], inv_b.inputs[1])
    c_lo = _math(ng, "MULTIPLY_ADD", b=0.40, x=-790, y=20)
    ng.links.new(inv_b.outputs[0], c_lo.inputs[0])
    ng.links.new(I["Light Balance"], c_lo.inputs[2])
    c_hi = _math(ng, "MULTIPLY_ADD", b=0.85, x=-790, y=-130)
    ng.links.new(inv_b.outputs[0], c_hi.inputs[0])
    ng.links.new(I["Light Balance"], c_hi.inputs[2])

    t2 = _range(ng, interp="SMOOTHSTEP", x=-600, y=120, label="coeur")
    ng.links.new(LP.outputs[0], t2.inputs[MR_VALUE])
    ng.links.new(c_lo.outputs[0], t2.inputs[MR_FROM_MIN])
    ng.links.new(c_hi.outputs[0], t2.inputs[MR_FROM_MAX])
    t2g = _math(ng, "MULTIPLY", x=-410, y=120)
    ng.links.new(t2.outputs[0], t2g.inputs[0])
    ng.links.new(I["Core Light"], t2g.inputs[1])

    # ---- 4. couleurs ombre et lumiere ----------------------------------
    # Un simple multiply base x teinte froide neutralise la couleur.
    # On assombrit d'abord, puis on transfere teinte et saturation en mode
    # COLOR: la valeur vient de l'albedo, la chromie vient de la palette.
    # Reponse en courbe: un mix lineaire vers le noir laisse les ombres
    # trop claires une fois converties en sRGB.
    inv_d = _math(ng, "SUBTRACT", a=1.0, x=-620, y=-300, label="inv depth")
    ng.links.new(I["Shadow Depth"], inv_d.inputs[1])
    dark = _math(ng, "POWER", b=1.6, x=-450, y=-300, label="assombrir")
    ng.links.new(inv_d.outputs[0], dark.inputs[0])

    sh_dark = _mix_c(ng, "MULTIPLY", 1.0, x=-250, y=-120, label="ombre value")
    ng.links.new(BASE, sh_dark.inputs[MIX_A_C])
    ng.links.new(dark.outputs[0], sh_dark.inputs[MIX_B_C])

    sh_col = _mix_c(ng, "COLOR", 0.55, x=-60, y=-120, label="ombre chromie")
    ng.links.new(I["Hue Split"], sh_col.inputs[MIX_FAC])
    ng.links.new(sh_dark.outputs[MIX_OUT_C], sh_col.inputs[MIX_A_C])
    ng.links.new(I["Shadow Tint"], sh_col.inputs[MIX_B_C])

    li_mul = _mix_c(ng, "MULTIPLY", 1.0, x=-450, y=180, label="lumiere value")
    ng.links.new(BASE, li_mul.inputs[MIX_A_C])
    ng.links.new(I["Light Tint"], li_mul.inputs[MIX_B_C])

    hs_l = _math(ng, "MULTIPLY", b=0.35, x=-450, y=340, label="split lumiere")
    ng.links.new(I["Hue Split"], hs_l.inputs[0])

    li_col = _mix_c(ng, "COLOR", 0.2, x=-250, y=180, label="lumiere chromie")
    ng.links.new(hs_l.outputs[0], li_col.inputs[MIX_FAC])
    ng.links.new(li_mul.outputs[MIX_OUT_C], li_col.inputs[MIX_A_C])
    ng.links.new(I["Light Tint"], li_col.inputs[MIX_B_C])

    core_col = _mix_c(ng, "SCREEN", 0.14, x=-60, y=180, label="coeur lumiere")
    ng.links.new(li_col.outputs[MIX_OUT_C], core_col.inputs[MIX_A_C])
    ng.links.new(I["Light Tint"], core_col.inputs[MIX_B_C])

    lit = _mix_c(ng, "MIX", 0.5, x=180, y=40, label="ombre vers lumiere")
    ng.links.new(T1, lit.inputs[MIX_FAC])
    ng.links.new(sh_col.outputs[MIX_OUT_C], lit.inputs[MIX_A_C])
    ng.links.new(li_col.outputs[MIX_OUT_C], lit.inputs[MIX_B_C])

    lit2 = _mix_c(ng, "MIX", 0.5, x=380, y=40, label="plus coeur")
    ng.links.new(t2g.outputs[0], lit2.inputs[MIX_FAC])
    ng.links.new(lit.outputs[MIX_OUT_C], lit2.inputs[MIX_A_C])
    ng.links.new(core_col.outputs[MIX_OUT_C], lit2.inputs[MIX_B_C])

    # Trame de touches sur les aplats. Appliquee ici, avant le rim et le
    # speculaire, pour ne pas hacher les bords ni les hautes lumieres.
    lit3 = _mix_c(ng, "MULTIPLY", 1.0, x=520, y=40, label="touche de brosse")
    ng.links.new(lit2.outputs[MIX_OUT_C], lit3.inputs[MIX_A_C])
    ng.links.new(pv.outputs[0], lit3.inputs[MIX_B_C])

    # ---- 4b. hachures d'ombre -------------------------------------------
    # Trame de traits paralleles, orientable, confinee au cote ombre du
    # terminator. Une hachure qui deborde sur la lumiere lit comme une
    # texture de surface et non comme un ombrage dessine.
    h_ang = _math(ng, "MULTIPLY", b=6.2831853, x=340, y=-1700, label="angle")
    ng.links.new(I["Hatch Angle"], h_ang.inputs[0])

    h_rot = ng.nodes.new("ShaderNodeVectorRotate")
    h_rot.rotation_type = "Z_AXIS"
    h_rot.location = (520, -1700)
    ng.links.new(coord.outputs["Object"], h_rot.inputs["Vector"])
    ng.links.new(h_ang.outputs[0], h_rot.inputs["Angle"])

    h_wave = ng.nodes.new("ShaderNodeTexWave")
    h_wave.wave_type = "BANDS"
    h_wave.bands_direction = "X"
    h_wave.wave_profile = "SIN"
    h_wave.location = (700, -1700)
    h_wave.inputs["Distortion"].default_value = 1.6
    h_wave.inputs["Detail"].default_value = 2.0
    ng.links.new(h_rot.outputs["Vector"], h_wave.inputs["Vector"])
    ng.links.new(I["Hatch Scale"], h_wave.inputs["Scale"])

    h_line = _range(ng, 0.30, 0.62, 1.0, 0.0, "SMOOTHSTEP", x=880, y=-1700,
                    label="trait")
    ng.links.new(h_wave.outputs["Fac"], h_line.inputs[MR_VALUE])

    h_sh = _math(ng, "SUBTRACT", a=1.0, x=880, y=-1880, label="cote ombre")
    ng.links.new(T1, h_sh.inputs[1])
    h_m = _math(ng, "MULTIPLY", x=1060, y=-1700)
    ng.links.new(h_line.outputs[0], h_m.inputs[0])
    ng.links.new(h_sh.outputs[0], h_m.inputs[1])

    h_gate = _math(ng, "MULTIPLY", x=1240, y=-1700, label="dose hachure")
    ng.links.new(h_m.outputs[0], h_gate.inputs[0])
    ng.links.new(I["Hatch Amount"], h_gate.inputs[1])
    h_dark = _math(ng, "MULTIPLY_ADD", b=-0.85, x=1420, y=-1700)
    h_dark.inputs[2].default_value = 1.0
    ng.links.new(h_gate.outputs[0], h_dark.inputs[0])

    lit4 = _mix_c(ng, "MULTIPLY", 1.0, x=520, y=-200, label="hachures")
    ng.links.new(lit3.outputs[MIX_OUT_C], lit4.inputs[MIX_A_C])
    ng.links.new(h_dark.outputs[0], lit4.inputs[MIX_B_C])

    # ---- 5. ambiance hemispherique -------------------------------------
    geo = n.new("ShaderNodeNewGeometry")
    geo.location = (-1500, -1250)
    sep = n.new("ShaderNodeSeparateXYZ")
    sep.location = (-1320, -1250)
    ng.links.new(geo.outputs["Normal"], sep.inputs["Vector"])

    up = _range(ng, 0.0, 1.0, 0.0, 1.0, "SMOOTHSTEP", x=-1140, y=-1200,
                label="vers le haut")
    ng.links.new(sep.outputs["Z"], up.inputs[MR_VALUE])
    dn = _range(ng, -0.9, 0.15, 1.0, 0.0, "SMOOTHSTEP", x=-1140, y=-1400,
                label="vers le bas")
    ng.links.new(sep.outputs["Z"], dn.inputs[MR_VALUE])

    sh_mask = _math(ng, "SUBTRACT", a=1.0, x=-940, y=-1520,
                    label="masque ombre")
    ng.links.new(T1, sh_mask.inputs[1])
    amb_gate = _math(ng, "MULTIPLY_ADD", b=0.65, x=-760, y=-1520, label="gate")
    amb_gate.inputs[2].default_value = 0.35
    ng.links.new(sh_mask.outputs[0], amb_gate.inputs[0])

    amb_g2 = _math(ng, "MULTIPLY", x=-580, y=-1520)
    ng.links.new(amb_gate.outputs[0], amb_g2.inputs[0])
    ng.links.new(I["Ambient Strength"], amb_g2.inputs[1])

    sky_f = _math(ng, "MULTIPLY", x=-400, y=-1200, label="f ciel")
    ng.links.new(up.outputs[0], sky_f.inputs[0])
    ng.links.new(amb_g2.outputs[0], sky_f.inputs[1])
    bnc_f = _math(ng, "MULTIPLY", x=-400, y=-1400, label="f sol")
    ng.links.new(dn.outputs[0], bnc_f.inputs[0])
    ng.links.new(amb_g2.outputs[0], bnc_f.inputs[1])

    sky_c = _mix_c(ng, "MULTIPLY", 1.0, x=-200, y=-1150, label="ciel")
    ng.links.new(BASE, sky_c.inputs[MIX_A_C])
    ng.links.new(I["Sky Tint"], sky_c.inputs[MIX_B_C])
    sky_o = _mix_c(ng, "MULTIPLY", 1.0, x=0, y=-1150, label="ciel scale")
    ng.links.new(sky_c.outputs[MIX_OUT_C], sky_o.inputs[MIX_A_C])
    ng.links.new(sky_f.outputs[0], sky_o.inputs[MIX_B_C])

    bnc_c = _mix_c(ng, "MULTIPLY", 1.0, x=-200, y=-1400, label="rebond")
    ng.links.new(BASE, bnc_c.inputs[MIX_A_C])
    ng.links.new(I["Bounce Color"], bnc_c.inputs[MIX_B_C])
    bnc_o = _mix_c(ng, "MULTIPLY", 1.0, x=0, y=-1400, label="rebond scale")
    ng.links.new(bnc_c.outputs[MIX_OUT_C], bnc_o.inputs[MIX_A_C])
    ng.links.new(bnc_f.outputs[0], bnc_o.inputs[MIX_B_C])

    # ---- 6. rim light ---------------------------------------------------
    lw = n.new("ShaderNodeLayerWeight")
    lw.location = (-1500, 900)
    lw.inputs["Blend"].default_value = 0.5
    ng.links.new(I["Normal"], lw.inputs["Normal"])

    rim_lo = _math(ng, "SUBTRACT", a=1.0, x=-1300, y=780, label="seuil rim")
    ng.links.new(I["Rim Width"], rim_lo.inputs[1])

    rim_m = _range(ng, 0.0, 1.0, 0.0, 1.0, "SMOOTHSTEP", x=-1100, y=900,
                   label="masque rim")
    ng.links.new(lw.outputs["Facing"], rim_m.inputs[MR_VALUE])
    ng.links.new(rim_lo.outputs[0], rim_m.inputs[MR_FROM_MIN])

    rim_f = _math(ng, "MULTIPLY", x=-900, y=900)
    ng.links.new(rim_m.outputs[0], rim_f.inputs[0])
    ng.links.new(I["Rim Strength"], rim_f.inputs[1])

    # Rim concentre du cote ombre: gate = 1 - backlight * masque lumiere.
    # Un lisere qui fait le tour complet de la silhouette lit comme un
    # detourage, pas comme un contre jour.
    rim_g = _math(ng, "MULTIPLY", x=-900, y=1060, label="gate contre jour")
    ng.links.new(I["Rim Backlight"], rim_g.inputs[0])
    ng.links.new(T1, rim_g.inputs[1])
    rim_gi = _math(ng, "SUBTRACT", a=1.0, x=-720, y=1060)
    ng.links.new(rim_g.outputs[0], rim_gi.inputs[1])
    rim_fb = _math(ng, "MULTIPLY", x=-720, y=900)
    ng.links.new(rim_f.outputs[0], rim_fb.inputs[0])
    ng.links.new(rim_gi.outputs[0], rim_fb.inputs[1])

    rim_o = _mix_c(ng, "MULTIPLY", 1.0, x=-540, y=900, label="rim")
    ng.links.new(I["Rim Color"], rim_o.inputs[MIX_A_C])
    ng.links.new(rim_fb.outputs[0], rim_o.inputs[MIX_B_C])

    # ---- 7. speculaire stylise ------------------------------------------
    gl = n.new("ShaderNodeBsdfGlossy")
    gl.location = (-1500, 1250)
    gl.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    ng.links.new(I["Roughness"], gl.inputs["Roughness"])
    ng.links.new(I["Normal"], gl.inputs["Normal"])

    s2g = n.new("ShaderNodeShaderToRGB")
    s2g.location = (-1300, 1250)
    ng.links.new(gl.outputs["BSDF"], s2g.inputs["Shader"])
    lum2 = n.new("ShaderNodeRGBToBW")
    lum2.location = (-1130, 1250)
    ng.links.new(s2g.outputs["Color"], lum2.inputs["Color"])

    sg = _math(ng, "MULTIPLY", x=-960, y=1250, label="gain spec")
    ng.links.new(lum2.outputs["Val"], sg.inputs[0])
    ng.links.new(I["Light Gain"], sg.inputs[1])
    sg1 = _math(ng, "ADD", b=1.0, x=-960, y=1110)
    ng.links.new(sg.outputs[0], sg1.inputs[0])
    L2 = _math(ng, "DIVIDE", x=-790, y=1250, label="spec normalise")
    ng.links.new(sg.outputs[0], L2.inputs[0])
    ng.links.new(sg1.outputs[0], L2.inputs[1])

    sp_thr = _range(ng, 0.0, 1.0, 0.45, 0.88, "LINEAR", x=-1300, y=1450,
                    label="seuil spec")
    ng.links.new(I["Spec Sharpness"], sp_thr.inputs[MR_VALUE])
    sp_soft = _range(ng, 0.0, 1.0, 0.30, 0.02, "LINEAR", x=-1300, y=1620,
                     label="douceur spec")
    ng.links.new(I["Spec Sharpness"], sp_soft.inputs[MR_VALUE])
    sp_max = _math(ng, "ADD", x=-1100, y=1550)
    ng.links.new(sp_thr.outputs[0], sp_max.inputs[0])
    ng.links.new(sp_soft.outputs[0], sp_max.inputs[1])

    sp_m = _range(ng, interp="SMOOTHSTEP", x=-620, y=1300, label="masque spec")
    ng.links.new(L2.outputs[0], sp_m.inputs[MR_VALUE])
    ng.links.new(sp_thr.outputs[0], sp_m.inputs[MR_FROM_MIN])
    ng.links.new(sp_max.outputs[0], sp_m.inputs[MR_FROM_MAX])

    # Pas de speculaire dans l'ombre: physiquement faux, mais c'est la regle
    # en peinture et ca empeche le lavage general de l'image.
    sp_gate = _math(ng, "MULTIPLY", x=-440, y=1450, label="gate lumiere")
    ng.links.new(sp_m.outputs[0], sp_gate.inputs[0])
    ng.links.new(T1, sp_gate.inputs[1])

    sp_f = _math(ng, "MULTIPLY", x=-260, y=1450)
    ng.links.new(sp_gate.outputs[0], sp_f.inputs[0])
    ng.links.new(I["Spec Strength"], sp_f.inputs[1])

    sp_o = _mix_c(ng, "MULTIPLY", 1.0, x=-80, y=1450, label="spec")
    ng.links.new(I["Spec Color"], sp_o.inputs[MIX_A_C])
    ng.links.new(sp_f.outputs[0], sp_o.inputs[MIX_B_C])

    # ---- 8. somme --------------------------------------------------------
    a1 = _mix_c(ng, "ADD", 1.0, x=620, y=0, label="plus ciel")
    ng.links.new(lit4.outputs[MIX_OUT_C], a1.inputs[MIX_A_C])
    ng.links.new(sky_o.outputs[MIX_OUT_C], a1.inputs[MIX_B_C])

    a2 = _mix_c(ng, "ADD", 1.0, x=800, y=0, label="plus rebond")
    ng.links.new(a1.outputs[MIX_OUT_C], a2.inputs[MIX_A_C])
    ng.links.new(bnc_o.outputs[MIX_OUT_C], a2.inputs[MIX_B_C])

    a3 = _mix_c(ng, "ADD", 1.0, x=980, y=0, label="plus rim")
    ng.links.new(a2.outputs[MIX_OUT_C], a3.inputs[MIX_A_C])
    ng.links.new(rim_o.outputs[MIX_OUT_C], a3.inputs[MIX_B_C])

    a4 = _mix_c(ng, "ADD", 1.0, x=1160, y=0, label="plus spec")
    ng.links.new(a3.outputs[MIX_OUT_C], a4.inputs[MIX_A_C])
    ng.links.new(sp_o.outputs[MIX_OUT_C], a4.inputs[MIX_B_C])

    # ---- 9. auto illumination -------------------------------------------
    # Ajoutee apres la somme: elle ne doit ni etre teintee par la palette ni
    # eteinte par l'ombre. Un masque branche sur Emission Strength suffit a
    # n'allumer qu'une zone.
    em_c = _mix_c(ng, "MULTIPLY", 1.0, x=1160, y=-380, label="emission")
    ng.links.new(I["Emission Color"], em_c.inputs[MIX_A_C])
    ng.links.new(I["Emission Strength"], em_c.inputs[MIX_B_C])

    a5 = _mix_c(ng, "ADD", 1.0, x=1340, y=0, label="plus emission")
    ng.links.new(a4.outputs[MIX_OUT_C], a5.inputs[MIX_A_C])
    ng.links.new(em_c.outputs[MIX_OUT_C], a5.inputs[MIX_B_C])

    em = n.new("ShaderNodeEmission")
    em.location = (1520, 0)
    em.inputs["Strength"].default_value = 1.0
    ng.links.new(a5.outputs[MIX_OUT_C], em.inputs["Color"])

    # ---- 10. opacite ------------------------------------------------------
    # Le groupe sort une emission, donc sans ce melange une texture alpha
    # serait ignoree et les feuillages resteraient des cartes pleines.
    tr = n.new("ShaderNodeBsdfTransparent")
    tr.location = (1520, -260)
    mix_sh = n.new("ShaderNodeMixShader")
    mix_sh.location = (1700, 0)
    ng.links.new(I["Alpha"], mix_sh.inputs[0])
    ng.links.new(tr.outputs[0], mix_sh.inputs[1])
    ng.links.new(em.outputs["Emission"], mix_sh.inputs[2])
    ng.links.new(mix_sh.outputs[0], go.inputs[0])

    _restore_instances(snap)
    return ng


# ---------------------------------------------------------------- presets

# Chaque preset ne touche qu'a la lumiere et l'ambiance, jamais a l'albedo.
# C'est ce qui fait l'unite visuelle: meme grammaire, decors differents.
PRESETS = {
    "jade_dusk": {
        "Light Tint": (1.0, 0.80, 0.52, 1.0),
        "Shadow Tint": (0.28, 0.44, 0.60, 1.0),
        "Sky Tint": (0.36, 0.72, 0.86, 1.0),
        "Bounce Color": (0.92, 0.46, 0.24, 1.0),
        "Rim Color": (0.52, 0.95, 0.90, 1.0),
        "Cavity Tint": (0.26, 0.20, 0.18, 1.0),
        "Shadow Depth": 0.70,
        "Ambient Strength": 0.20,
        "Rim Strength": 0.28,
    },
    "ember_forge": {
        "Light Tint": (1.0, 0.66, 0.34, 1.0),
        "Shadow Tint": (0.30, 0.26, 0.46, 1.0),
        "Sky Tint": (0.32, 0.30, 0.58, 1.0),
        "Bounce Color": (1.0, 0.36, 0.12, 1.0),
        "Rim Color": (1.0, 0.62, 0.30, 1.0),
        "Cavity Tint": (0.24, 0.12, 0.10, 1.0),
        "Shadow Depth": 0.76,
        "Ambient Strength": 0.22,
        "Rim Strength": 0.50,
    },
    "arctic_night": {
        "Light Tint": (0.82, 0.90, 1.0, 1.0),
        "Shadow Tint": (0.20, 0.30, 0.56, 1.0),
        "Sky Tint": (0.30, 0.52, 0.92, 1.0),
        "Bounce Color": (0.44, 0.56, 0.78, 1.0),
        "Rim Color": (0.70, 0.94, 1.0, 1.0),
        "Cavity Tint": (0.16, 0.20, 0.32, 1.0),
        "Shadow Depth": 0.74,
        "Ambient Strength": 0.24,
        "Rim Strength": 0.55,
    },
    "toxic_arcane": {
        "Light Tint": (0.88, 1.0, 0.72, 1.0),
        "Shadow Tint": (0.36, 0.24, 0.56, 1.0),
        "Sky Tint": (0.46, 0.34, 0.74, 1.0),
        "Bounce Color": (0.56, 1.0, 0.42, 1.0),
        "Rim Color": (0.68, 1.0, 0.48, 1.0),
        "Cavity Tint": (0.20, 0.16, 0.26, 1.0),
        "Shadow Depth": 0.72,
        "Ambient Strength": 0.21,
        "Rim Strength": 0.50,
    },
    "desert_noon": {
        "Light Tint": (1.0, 0.92, 0.74, 1.0),
        "Shadow Tint": (0.42, 0.46, 0.72, 1.0),
        "Sky Tint": (0.50, 0.70, 1.0, 1.0),
        "Bounce Color": (1.0, 0.70, 0.40, 1.0),
        "Rim Color": (1.0, 0.88, 0.62, 1.0),
        "Cavity Tint": (0.34, 0.24, 0.18, 1.0),
        "Shadow Depth": 0.60,
        "Ambient Strength": 0.26,
        "Rim Strength": 0.40,
    },
    # Lavis a l'encre: peu de chromie, hachures dans l'ombre, bandes nettes.
    "ink_wash": {
        "Light Tint": (0.98, 0.96, 0.92, 1.0),
        "Shadow Tint": (0.34, 0.38, 0.46, 1.0),
        "Sky Tint": (0.62, 0.68, 0.76, 1.0),
        "Bounce Color": (0.70, 0.68, 0.64, 1.0),
        "Rim Color": (0.92, 0.94, 1.0, 1.0),
        "Cavity Tint": (0.18, 0.18, 0.22, 1.0),
        "Shadow Depth": 0.80,
        "Ambient Strength": 0.18,
        "Rim Strength": 0.22,
        "Hue Split": 0.28,
        "Band Sharpness": 0.55,
        "Hatch Amount": 0.55,
    },
    # Pastel: ombres remontees, ecart chromatique doux, pas de noir.
    "pastel_dream": {
        "Light Tint": (1.0, 0.90, 0.86, 1.0),
        "Shadow Tint": (0.62, 0.60, 0.86, 1.0),
        "Sky Tint": (0.72, 0.80, 1.0, 1.0),
        "Bounce Color": (1.0, 0.78, 0.72, 1.0),
        "Rim Color": (1.0, 0.92, 0.96, 1.0),
        "Cavity Tint": (0.52, 0.44, 0.50, 1.0),
        "Shadow Depth": 0.42,
        "Ambient Strength": 0.38,
        "Rim Strength": 0.30,
        "Hue Split": 0.55,
        "Light Wrap": 0.30,
    },
    # Acier d'orage: lumiere blanche, ombres bleues, ambiance basse.
    "storm_iron": {
        "Light Tint": (0.92, 0.94, 0.98, 1.0),
        "Shadow Tint": (0.26, 0.34, 0.48, 1.0),
        "Sky Tint": (0.42, 0.52, 0.66, 1.0),
        "Bounce Color": (0.50, 0.52, 0.54, 1.0),
        "Rim Color": (0.80, 0.88, 1.0, 1.0),
        "Cavity Tint": (0.18, 0.20, 0.24, 1.0),
        "Shadow Depth": 0.78,
        "Ambient Strength": 0.18,
        "Rim Strength": 0.62,
        "Hue Split": 0.62,
    },
    # Moteur de jeu, modele additif: l'ambiante releve les ombres au lieu
    # de les multiplier, et il n'y a pas de speculaire. Voir engines.py.
    "wow_classic": {
        "Light Tint": (1.0, 0.95, 0.84, 1.0),
        "Shadow Tint": (0.52, 0.58, 0.72, 1.0),
        "Sky Tint": (0.46, 0.62, 0.86, 1.0),
        "Bounce Color": (0.62, 0.60, 0.48, 1.0),
        "Rim Color": (0.90, 0.94, 1.0, 1.0),
        "Cavity Tint": (0.42, 0.40, 0.36, 1.0),
        "Shadow Depth": 0.42,
        "Ambient Strength": 0.78,
        "Rim Strength": 0.10,
        "Hue Split": 0.22,
        "Light Balance": 0.26,
        "Terminator Width": 0.62,
        "Band Sharpness": 0.0,
        "Core Light": 0.0,
        "Light Wrap": 0.0,
    },
    "wow_night": {
        "Light Tint": (0.72, 0.82, 1.0, 1.0),
        "Shadow Tint": (0.34, 0.42, 0.66, 1.0),
        "Sky Tint": (0.26, 0.38, 0.68, 1.0),
        "Bounce Color": (0.28, 0.32, 0.44, 1.0),
        "Rim Color": (0.72, 0.86, 1.0, 1.0),
        "Cavity Tint": (0.26, 0.30, 0.42, 1.0),
        "Shadow Depth": 0.50,
        "Ambient Strength": 0.62,
        "Rim Strength": 0.18,
        "Hue Split": 0.26,
        "Light Balance": 0.28,
        "Terminator Width": 0.66,
        "Band Sharpness": 0.0,
        "Core Light": 0.0,
        "Light Wrap": 0.0,
    },
    # Cinematique: meme grammaire, mais on s'autorise le lisere de
    # silhouette et un peu de coeur de lumiere, comme les rendus maison.
    "wow_cinematic": {
        "Light Tint": (1.0, 0.92, 0.78, 1.0),
        "Shadow Tint": (0.44, 0.52, 0.74, 1.0),
        "Sky Tint": (0.42, 0.58, 0.86, 1.0),
        "Bounce Color": (0.72, 0.58, 0.42, 1.0),
        "Rim Color": (1.0, 0.94, 0.82, 1.0),
        "Cavity Tint": (0.34, 0.30, 0.28, 1.0),
        "Shadow Depth": 0.54,
        "Ambient Strength": 0.58,
        "Rim Strength": 0.55,
        "Hue Split": 0.34,
        "Light Balance": 0.34,
        "Terminator Width": 0.46,
        "Band Sharpness": 0.0,
        "Core Light": 0.18,
        "Light Wrap": 0.12,
    },
}

# Reglages de surface: la "matiere", independante de la palette.
SURFACES = {
    "skin": {"Roughness": 0.55, "Spec Strength": 0.25, "Spec Sharpness": 0.35,
             "Cavity Strength": 0.35, "Paint Breakup": 0.30,
             "Breakup Scale": 12.0, "Terminator Width": 0.34,
             "Band Sharpness": 0.12, "Paint Amount": 0.38,
             "Paint Scale": 11.0, "Edge Wobble": 0.45},
    "cloth": {"Roughness": 0.80, "Spec Strength": 0.12, "Spec Sharpness": 0.20,
              "Cavity Strength": 0.55, "Paint Breakup": 0.40,
              "Breakup Scale": 18.0, "Terminator Width": 0.30,
              "Band Sharpness": 0.20, "Paint Amount": 0.50,
              "Paint Scale": 9.0, "Edge Wobble": 0.60},
    "stone": {"Roughness": 0.75, "Spec Strength": 0.18, "Spec Sharpness": 0.45,
              "Cavity Strength": 0.70, "Paint Breakup": 0.55,
              "Breakup Scale": 5.0, "Terminator Width": 0.18,
              "Band Sharpness": 0.40, "Paint Amount": 0.55,
              "Paint Scale": 6.0, "Edge Wobble": 0.70},
    "metal": {"Roughness": 0.28, "Spec Strength": 0.80, "Spec Sharpness": 0.88,
              "Cavity Strength": 0.50, "Paint Breakup": 0.20,
              "Breakup Scale": 9.0, "Terminator Width": 0.12,
              "Band Sharpness": 0.60, "Paint Amount": 0.28,
              "Paint Scale": 10.0, "Edge Wobble": 0.35},
    "foliage": {"Roughness": 0.65, "Spec Strength": 0.30,
                "Spec Sharpness": 0.55, "Cavity Strength": 0.40,
                "Paint Breakup": 0.65, "Breakup Scale": 22.0,
                "Terminator Width": 0.26, "Band Sharpness": 0.35,
                "Paint Amount": 0.60, "Paint Scale": 14.0,
                "Edge Wobble": 0.75},
    # Matieres de moteur: aucun speculaire, aucune couche peinture. Le
    # detail vient de la texture, en ajouter dans le shader empile deux
    # langages de matiere qui ne se ressemblent pas.
    "wow_terrain": {"Roughness": 0.90, "Spec Strength": 0.0,
                    "Spec Sharpness": 0.0, "Cavity Strength": 0.10,
                    "Paint Breakup": 0.0, "Breakup Scale": 6.0,
                    "Terminator Width": 0.70, "Band Sharpness": 0.0,
                    "Paint Amount": 0.0, "Paint Scale": 8.0,
                    "Edge Wobble": 0.0, "Hatch Amount": 0.0},
    "wow_prop": {"Roughness": 0.75, "Spec Strength": 0.0,
                 "Spec Sharpness": 0.0, "Cavity Strength": 0.22,
                 "Paint Breakup": 0.0, "Breakup Scale": 8.0,
                 "Terminator Width": 0.62, "Band Sharpness": 0.0,
                 "Paint Amount": 0.0, "Paint Scale": 8.0,
                 "Edge Wobble": 0.0, "Hatch Amount": 0.0},
    "wow_character": {"Roughness": 0.62, "Spec Strength": 0.12,
                      "Spec Sharpness": 0.30, "Cavity Strength": 0.28,
                      "Paint Breakup": 0.0, "Breakup Scale": 10.0,
                      "Terminator Width": 0.52, "Band Sharpness": 0.0,
                      "Paint Amount": 0.0, "Paint Scale": 10.0,
                      "Edge Wobble": 0.0, "Hatch Amount": 0.0},
}


def apply_settings(node, settings):
    """Applique un dict {nom_socket: valeur} sur un noeud de groupe."""
    for k, v in settings.items():
        if k in node.inputs:
            node.inputs[k].default_value = v
    return node


# ------------------------------------------------------------- materiaux

def _group_node_of(mat):
    for nd in mat.node_tree.nodes:
        if nd.type == "GROUP" and nd.node_tree and nd.node_tree.name == GROUP_NAME:
            return nd
    return None


def make_material(name, preset="jade_dusk", surface="stone", base_color=None):
    """Cree un materiau utilisant le node group."""
    ng = bpy.data.node_groups.get(GROUP_NAME) or build_group()
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (300, 0)
    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.location = (0, 0)
    grp.width = 260
    nt.links.new(grp.outputs[0], out.inputs["Surface"])

    apply_settings(grp, PRESETS.get(preset, {}))
    apply_settings(grp, SURFACES.get(surface, {}))
    if base_color is not None:
        grp.inputs["Base Color"].default_value = base_color
    return mat


def stylize_material(mat, preset="jade_dusk", surface="stone",
                     keep_textures=True):
    """Branche le systeme stylise sur un materiau Principled existant.

    Les textures ne sont pas remplacees: Base Color, Normal et Roughness
    sont rebranches tels quels sur le groupe. Le Principled est conserve,
    simplement debranche de la sortie, ce qui rend l'operation reversible
    via restore_material().
    """
    ng = bpy.data.node_groups.get(GROUP_NAME) or build_group()
    if not mat.use_nodes:
        mat.use_nodes = True
    nt = mat.node_tree

    existing = _group_node_of(mat)
    if existing:
        apply_settings(existing, PRESETS.get(preset, {}))
        apply_settings(existing, SURFACES.get(surface, {}))
        return mat

    principled = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"),
                      None)
    src = {}
    scalars = {}
    base_rgba = None
    if principled and keep_textures:
        sc = principled.inputs["Base Color"]
        if sc.is_linked:
            src["Base Color"] = sc.links[0].from_socket
        else:
            base_rgba = tuple(sc.default_value)
        # Normal, Roughness et Alpha sont repris tels quels: branchement si
        # une texture les alimente, valeur sinon. C'est ce qui rend la
        # conversion indolore sur un fichier deja texture.
        for key in ("Normal", "Roughness", "Alpha"):
            s = principled.inputs.get(key)
            if s is None:
                continue
            if s.is_linked:
                src[key] = s.links[0].from_socket
            elif key != "Normal":
                scalars[key] = s.default_value

    out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL"), None)
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        out.location = (500, 0)

    grp = nt.nodes.new("ShaderNodeGroup")
    grp.node_tree = ng
    grp.name = "CYM_Surface"
    grp.location = (out.location.x - 340, out.location.y)
    grp.width = 260

    apply_settings(grp, PRESETS.get(preset, {}))
    apply_settings(grp, SURFACES.get(surface, {}))
    if base_rgba:
        grp.inputs["Base Color"].default_value = base_rgba
    for key, value in scalars.items():
        if key in grp.inputs:
            grp.inputs[key].default_value = value
    for key, sock in src.items():
        if key in grp.inputs:
            nt.links.new(sock, grp.inputs[key])

    if principled:
        # On garde le Principled de cote: retour arriere en un clic.
        principled.location = (out.location.x - 340, out.location.y - 620)
        for lk in list(principled.outputs[0].links):
            nt.links.remove(lk)
    nt.links.new(grp.outputs[0], out.inputs["Surface"])
    return mat


def restore_material(mat):
    """Rebranche le Principled d'origine et retire le groupe stylise."""
    if not mat.use_nodes:
        return mat
    nt = mat.node_tree
    grp = _group_node_of(mat)
    principled = next((x for x in nt.nodes if x.type == "BSDF_PRINCIPLED"),
                      None)
    out = next((x for x in nt.nodes if x.type == "OUTPUT_MATERIAL"), None)
    if grp:
        nt.nodes.remove(grp)
    if principled and out:
        nt.links.new(principled.outputs[0], out.inputs["Surface"])
    return mat


def restore_all():
    return [m.name for m in bpy.data.materials
            if m.use_nodes and _group_node_of(m) and restore_material(m)]


def stylize_object(obj, preset="jade_dusk", surface="stone"):
    for slot in obj.material_slots:
        if slot.material:
            stylize_material(slot.material, preset, surface)
    return obj


def set_preset(preset=None, surface=None, only=None):
    """Repropage un preset sur tous les materiaux du fichier qui utilisent
    le groupe. `only` = liste de noms de materiaux pour restreindre."""
    touched = []
    for mat in bpy.data.materials:
        if only and mat.name not in only:
            continue
        if not mat.use_nodes:
            continue
        grp = _group_node_of(mat)
        if not grp:
            continue
        if preset:
            apply_settings(grp, PRESETS.get(preset, {}))
        if surface:
            apply_settings(grp, SURFACES.get(surface, {}))
        touched.append(mat.name)
    return touched


# ------------------------------------------------------------------ monde

# Ciels assortis aux palettes. Le monde colore la scene avant meme les
# lampes: une palette chaude sous un ciel bleu ne tient pas ensemble.
WORLDS = {
    "jade_dusk": ((0.10, 0.16, 0.30, 1.0), (0.30, 0.28, 0.34, 1.0),
                  (0.16, 0.11, 0.09, 1.0), 0.60),
    "ember_forge": ((0.10, 0.07, 0.14, 1.0), (0.34, 0.18, 0.16, 1.0),
                    (0.20, 0.09, 0.05, 1.0), 0.55),
    "arctic_night": ((0.05, 0.09, 0.22, 1.0), (0.18, 0.26, 0.44, 1.0),
                     (0.10, 0.13, 0.22, 1.0), 0.70),
    "toxic_arcane": ((0.08, 0.10, 0.18, 1.0), (0.20, 0.30, 0.20, 1.0),
                     (0.12, 0.14, 0.10, 1.0), 0.60),
    "desert_noon": ((0.32, 0.48, 0.74, 1.0), (0.62, 0.62, 0.58, 1.0),
                    (0.34, 0.26, 0.18, 1.0), 0.90),
    "ink_wash": ((0.62, 0.64, 0.66, 1.0), (0.74, 0.74, 0.72, 1.0),
                 (0.46, 0.46, 0.44, 1.0), 0.85),
    "pastel_dream": ((0.56, 0.66, 0.86, 1.0), (0.88, 0.78, 0.82, 1.0),
                     (0.66, 0.60, 0.64, 1.0), 0.95),
    "storm_iron": ((0.14, 0.17, 0.22, 1.0), (0.34, 0.37, 0.40, 1.0),
                   (0.16, 0.17, 0.18, 1.0), 0.65),
    "wow_classic": ((0.16, 0.40, 0.74, 1.0), (0.62, 0.78, 0.90, 1.0),
                    (0.28, 0.30, 0.24, 1.0), 1.05),
    "wow_night": ((0.04, 0.08, 0.24, 1.0), (0.16, 0.26, 0.48, 1.0),
                  (0.08, 0.10, 0.16, 1.0), 0.80),
    "wow_cinematic": ((0.14, 0.34, 0.66, 1.0), (0.68, 0.74, 0.82, 1.0),
                      (0.24, 0.22, 0.20, 1.0), 0.95),
}


def build_world(name="CYM_World", zenith=None, horizon=None, ground=None,
                strength=None, assign=True, preset=None):
    """Monde degrade trois zones, assorti a la palette.

    preset choisit un ciel dans WORLDS. Les couleurs passees explicitement
    l'emportent, ce qui laisse regler un ciel a la main sans perdre le
    reste du preset.
    """
    z, h, gr, s = WORLDS.get(preset or "", WORLDS["jade_dusk"])
    zenith = zenith or z
    horizon = horizon or h
    ground = ground or gr
    strength = s if strength is None else strength
    w = bpy.data.worlds.get(name) or bpy.data.worlds.new(name)
    w.use_nodes = True
    nt = w.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputWorld")
    out.location = (500, 0)
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.location = (300, 0)
    bg.inputs["Strength"].default_value = strength
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (0, 0)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-200, 0)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.location = (-380, 0)
    mr.inputs[1].default_value = -1.0
    mr.inputs[2].default_value = 1.0
    coord = nt.nodes.new("ShaderNodeTexCoord")
    coord.location = (-580, 0)

    nt.links.new(coord.outputs["Generated"], sep.inputs["Vector"])
    nt.links.new(sep.outputs["Z"], mr.inputs[0])
    nt.links.new(mr.outputs[0], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    el = ramp.color_ramp.elements
    el[0].position = 0.0
    el[0].color = ground
    el[1].position = 0.52
    el[1].color = horizon
    e2 = el.new(1.0)
    e2.color = zenith
    ramp.color_ramp.interpolation = "EASE"

    if assign:
        bpy.context.scene.world = w
    return w


# ------------------------------------------------------------ banc d'essai

PREVIEW_COLLECTION = "CYM_Preview"
PREVIEW_ORIGIN = (100.0, 0.0, 0.0)


def build_preview(preset="jade_dusk"):
    """Cree un banc d'essai isole (collection CYM_Preview) avec formes,
    lampes et camera dediees. Supprimer la collection annule tout."""
    scene = bpy.context.scene
    col = bpy.data.collections.get(PREVIEW_COLLECTION)
    if col:
        for ob in list(col.objects):
            bpy.data.objects.remove(ob, do_unlink=True)
    else:
        col = bpy.data.collections.new(PREVIEW_COLLECTION)
        scene.collection.children.link(col)

    ox, oy, oz = PREVIEW_ORIGIN

    def link(ob):
        for c in ob.users_collection:
            c.objects.unlink(ob)
        col.objects.link(ob)
        return ob

    mats = {
        "stone": make_material("CYM_Preview_Stone", preset, "stone",
                               (0.42, 0.40, 0.38, 1.0)),
        "skin": make_material("CYM_Preview_Skin", preset, "skin",
                              (0.72, 0.48, 0.36, 1.0)),
        "metal": make_material("CYM_Preview_Metal", preset, "metal",
                               (0.62, 0.58, 0.44, 1.0)),
        "cloth": make_material("CYM_Preview_Cloth", preset, "cloth",
                               (0.32, 0.44, 0.40, 1.0)),
        "ground": make_material("CYM_Preview_Ground", preset, "stone",
                                (0.26, 0.24, 0.22, 1.0)),
    }

    bpy.ops.mesh.primitive_plane_add(size=14, location=(ox, oy, oz))
    ground = link(bpy.context.object)
    ground.name = "CYM_P_Ground"
    ground.data.materials.append(mats["ground"])

    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.1, segments=48, ring_count=24,
                                         location=(ox - 2.6, oy, oz + 1.1))
    sph = link(bpy.context.object)
    sph.name = "CYM_P_Sphere"
    bpy.ops.object.shade_smooth()
    sph.data.materials.append(mats["skin"])

    bpy.ops.mesh.primitive_monkey_add(size=2.2, location=(ox, oy, oz + 1.2))
    suz = link(bpy.context.object)
    suz.name = "CYM_P_Head"
    suz.rotation_euler = (1.3, 0.0, 0.55)
    bpy.ops.object.shade_smooth()
    suz.data.materials.append(mats["stone"])

    bpy.ops.mesh.primitive_torus_add(major_radius=0.95, minor_radius=0.32,
                                     major_segments=48, minor_segments=18,
                                     location=(ox + 2.8, oy - 0.4, oz + 1.0))
    tor = link(bpy.context.object)
    tor.name = "CYM_P_Torus"
    tor.rotation_euler = (0.9, 0.2, 0.0)
    bpy.ops.object.shade_smooth()
    tor.data.materials.append(mats["metal"])

    bpy.ops.mesh.primitive_cube_add(size=1.6, location=(ox + 1.4, oy + 2.2,
                                                        oz + 0.8))
    cub = link(bpy.context.object)
    cub.name = "CYM_P_Block"
    cub.rotation_euler = (0.0, 0.0, 0.6)
    cub.data.materials.append(mats["cloth"])

    # Rig deux points: une key dominante, un contre jour discret.
    # Le shader lit le contraste key / ambiance, un fill trop fort le detruit.
    key = bpy.data.lights.new("CYM_P_KeyData", type="SUN")
    key.energy = 5.0
    key.color = (1.0, 0.90, 0.74)
    key.angle = 0.10
    key_o = link(bpy.data.objects.new("CYM_P_Key", key))
    key_o.location = (ox - 4, oy - 5, oz + 7)
    key_o.rotation_euler = (1.05, 0.0, -1.25)

    fill = bpy.data.lights.new("CYM_P_RimData", type="AREA")
    fill.energy = 220.0
    fill.color = (0.52, 0.82, 1.0)
    fill.size = 3.0
    fill_o = link(bpy.data.objects.new("CYM_P_Rim", fill))
    fill_o.location = (ox + 5.5, oy + 6.5, oz + 4)
    fill_o.rotation_euler = (1.15, 0.0, 2.55)

    cam_d = bpy.data.cameras.new("CYM_P_CamData")
    cam_d.lens = 50
    cam_o = link(bpy.data.objects.new("CYM_PreviewCam", cam_d))
    cam_o.location = (ox + 0.2, oy - 13.5, oz + 4.6)
    cam_o.rotation_euler = (1.32, 0.0, 0.02)

    return col, cam_o


def install(world=True, preview=False, preset="jade_dusk",
            view_transform="Standard"):
    """Pose le systeme sur la scene: groupe, monde, transformation de vue.

    view_transform: "Standard" respecte la palette telle qu'ecrite dans le
    shader, ce qui est le reglage a garder en NPR. "AgX" desature les hautes
    lumieres et defait une partie du travail de la palette.
    """
    build_group()
    if world:
        build_world(preset=preset)
    if preview:
        build_preview(preset)
    if view_transform:
        bpy.context.scene.view_settings.view_transform = view_transform
    return GROUP_NAME
