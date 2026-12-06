"""Reproducible 90-frame VMD controls for fitting a user's skirt."""
from dataclasses import dataclass
from functools import lru_cache
import math
from pathlib import Path
import struct

import numpy as np

from .rigging import load_pmx


PRESETS = {
    "knee": ("顶膝", "左膝向前抬起，右脚支撑"),
    "sway": ("摇摆", "双脚着地，骨盆左右换向"),
    "turn": ("旋转", "绕竖轴转一圈，减速停住"),
    "jump": ("跳跃", "屈膝起跳，双脚离地后落地缓冲"),
}
IDENTITY = (0., 0., 0., 1.)
ZERO = (0., 0., 0.)
LINEAR = bytes(([20]*8 + [107]*8)*4)
KEY = struct.Struct("<15sI7f64s")


@dataclass
class Leg:
    side: str
    hip: np.ndarray
    knee: np.ndarray
    ankle: np.ndarray
    target: np.ndarray
    ik: str | None
    inherits_center: bool
    fk: tuple


@dataclass
class Rig:
    center: np.ndarray
    center_name: str
    master: str | None
    size: float
    legs: list


def _vmd_name(name, fallback):
    try:
        if len(name.encode("cp932")) <= 15:
            return name
    except UnicodeEncodeError:
        pass
    return fallback


@lru_cache(maxsize=96)
def _layout(path, size, snapshot_ns, left, right):
    model = load_pmx(path)
    bones = model.bones
    by_name = {b.name: i for i, b in enumerate(bones)}
    by_english = {b.name_e.lower(): i for i, b in enumerate(bones) if b.name_e}

    def find(*names):
        return next((by_name[n] for n in names if n in by_name),
                    next((by_english[n.lower()] for n in names if n.lower() in by_english), None))

    def ancestor(child, parent):
        visited = set()
        while child is not None and 0 <= child < len(bones) and child not in visited:
            if child == parent:
                return True
            visited.add(child)
            child = bones[child].parent
        return False

    origin = find("センター", "Center", "center", "センタ", "Root", "root", "Armature", "Hips", "hips")
    if origin is None:
        origin = next((i for i, b in enumerate(bones) if b.parent < 0), 0)
    center = np.array(bones[origin].location)
    master = by_name.get("全ての親")
    if master is not None and not ancestor(origin, master):
        master = None
    legs, lengths = [], []
    for side, english, initial, explicit in (("左", "Left", "L", left), ("右", "Right", "R", right)):
        hip = explicit if explicit is not None and 0 <= explicit < len(bones) else find(
            side+"足", english+"UpperLeg", "thigh."+initial, side+"大腿")
        knee = find(side+"ひざ", side+"膝", english+"LowerLeg", "shin."+initial)
        ankle = find(side+"足首", english+"Foot", "foot."+initial)
        foot = find(side+"足ＩＫ", side+"足IK", english+"FootIK", english+" Leg IK")
        if foot is not None and not bones[foot].isIK:
            foot = None
        if knee is None and ankle is not None and hip is not None:
            parent = bones[ankle].parent
            if parent >= 0 and ancestor(parent, hip) and parent != hip:
                knee = parent
        if any(i is None for i in (hip, knee, ankle)):
            continue
        a, b, c = [np.array(bones[i].location) for i in (hip, knee, ankle)]
        length = np.linalg.norm(b-a) + np.linalg.norm(c-b)
        if length <= 1e-4:
            continue
        lengths.append(length)
        has_ik = foot is not None
        target = np.array(bones[foot].location) if has_ik else c
        ik_name = _vmd_name(bones[foot].name, side+"足ＩＫ") if has_ik else None
        fk = tuple(_vmd_name(bones[i].name, n) for i, n in zip((hip,knee,ankle), (side+"足",side+"ひざ",side+"足首")))
        legs.append(Leg(side, a, b, c, target, ik_name, ancestor(foot, origin), fk))
        if master is not None and not all(ancestor(i, master) for i in (hip, foot) if i is not None):
            master = None
    height = np.ptp([b.location[1] for b in bones])
    factor = float(np.mean(lengths)) if lengths else max(.1, .48*height)
    return Rig(center, _vmd_name(bones[origin].name, "センター"),
               bones[master].name if master is not None else None, factor, legs)


def _ramp(frame, a, b):
    t = min(1., max(0., (frame-a)/(b-a)))
    return t*t*(3.-2.*t)


def _angles(yaw=0., roll=0.):
    # Compose yaw about Y with roll about Z, preserving signs through a full turn.
    y, z = math.radians(yaw)*.5, math.radians(roll)*.5
    return (math.sin(y)*math.sin(z), math.sin(y)*math.cos(z),
            math.cos(y)*math.sin(z), math.cos(y)*math.cos(z))


def _rotate(q, v, inverse=False):
    xyz = np.asarray(q[:3]) * (-1. if inverse else 1.)
    return v + 2.*np.cross(xyz, np.cross(xyz, v) + q[3]*v)


def _pitch(degrees):
    a = math.radians(degrees)*.5
    return (math.sin(a), 0., 0., math.cos(a))


def _pose(name, frame):
    """Center translations and foot goals use fractions of total thigh + shin length."""
    offset = np.zeros(3)
    feet = {"左": np.zeros(3), "右": np.zeros(3)}
    yaw = roll = 0.
    if name == "knee":
        load = _ramp(frame, 4, 22) - _ramp(frame, 62, 82)
        lift = _ramp(frame, 16, 39) - _ramp(frame, 51, 72)
        offset[:] = (-.065*load, -.025*load, 0.)
        feet["左"][:] = (0., .325*lift, -.185*lift)
    elif name == "sway":
        # A full left-to-right-to-left weight transfer, then settle in the middle.
        wave = (_ramp(frame, 3, 19) - 2.*_ramp(frame, 19, 43)
                + 1.8*_ramp(frame, 43, 66) - .8*_ramp(frame, 66, 83))
        offset[:] = (.12*wave, -.022*wave*wave, 0.)
        yaw, roll = 7.*wave, 6.*wave
    elif name == "turn":
        yaw = 360.*_ramp(frame, 5, 75)
    elif name == "jump":
        if frame <= 22:
            offset[1] = -.15*_ramp(frame, 5, 22)
        elif frame < 30:
            offset[1] = -.15*(1.-((frame-22)/8.)**2)
        elif frame <= 50:
            t = (frame-30)/20.
            height = .22*4.*t*(1.-t)
            tuck = math.sin(math.pi*t)**2
            offset[1] = height
            for foot in feet.values():
                foot[:] = (0., height+.07*tuck, .04*tuck)
        elif frame <= 57:
            offset[1] = -.14*(1.-((57-frame)/7.)**2)
        else:
            offset[1] = -.14*(1.-_ramp(frame, 57, 76))
    else:
        raise ValueError(f"未知的内置动作：{name}")
    return offset, _angles(yaw, roll), feet


def _fk_angles(leg, relative_target):
    # Two-link sagittal IK for rigs that only expose FK thighs and knees.
    upper, lower = leg.knee-leg.hip, leg.ankle-leg.knee
    a, b = np.linalg.norm(upper[1:]), np.linalg.norm(lower[1:])
    if min(a, b) < 1e-5:
        return (0., 0., 0.)
    def pitch(v):
        return math.atan2(-v[2], -v[1])
    distance = float(np.clip(np.linalg.norm(relative_target[1:]), abs(a-b)+1e-6, a+b))
    def acos(value):
        return math.acos(max(-1., min(1., value)))
    up = pitch(relative_target) + acos((a*a+distance*distance-b*b)/(2.*a*distance)) - pitch(upper)
    down = acos((a*a+b*b-distance*distance)/(2.*a*b)) - math.pi - (pitch(lower)-pitch(upper))
    return tuple(math.degrees(x) for x in (up, down, -up-down))


def write_drive(name, output, model_path, left=None, right=None):
    path = Path(model_path).resolve()
    stamp = path.stat()
    rig = _layout(str(path), stamp.st_size, stamp.st_mtime_ns, left, right)
    records = []
    def key(bone, position=ZERO, rotation=IDENTITY):
        records.append(KEY.pack(bone.encode("cp932"), frame, *position, *rotation, LINEAR))
    for frame in range(91):
        offset, rotation, feet = _pose(name, frame)
        offset *= rig.size
        master_turn = name == "turn" and rig.master is not None
        if master_turn:
            key(rig.master, rotation=rotation)
            continue
        key(rig.center_name, offset, rotation)
        for leg in rig.legs:
            foot = feet[leg.side]*rig.size
            # The center can be a parent of the IK controller or its sibling.
            # Convert each world-space goal into the controller's parent space.
            target = leg.target-rig.center
            desired = _rotate(rotation, target) if name == "turn" else target+foot
            if name != "turn":
                # Seed near-straight knees so ankle IK can immediately converge.
                # With no ankle IK, the last FK rotation levels the foot.
                local = _rotate(rotation, desired-offset, inverse=True) - (leg.hip-rig.center)
                controls = leg.fk[:2] if leg.ik else leg.fk
                for bone, angle in zip(controls, _fk_angles(leg, local)):
                    key(bone, rotation=_pitch(angle))
            if leg.ik:
                if leg.inherits_center:
                    translation = _rotate(rotation, desired-offset, inverse=True)-target
                    q = IDENTITY if name == "turn" else tuple(-v for v in rotation[:3])+(rotation[3],)
                else:
                    translation = desired-target
                    q = rotation if name == "turn" else IDENTITY
                key(leg.ik, translation, q)
    header = struct.pack("<30s20sI", b"Vocaloid Motion Data 0002", b"SkirtPickerDrive", len(records))
    Path(output).write_bytes(header+b"".join(records)+bytes(20))
