from __future__ import annotations

from typing import Optional

# Cross-simulator corner name catalog matched by track alias + normalized lap fraction (0.0 .. 1.0).
# Works across ACC, iRacing, LMU, and GT7 even when track IDs or lengths differ slightly.
TRACK_CORNER_CATALOG: list[tuple[tuple[str, ...], list[tuple[float, str]]]] = [
    (
        ("spa", "francorchamps"),
        [
            (0.055, "T1 La Source"),
            (0.165, "T2-4 Eau Rouge / Raidillon"),
            (0.355, "T5-7 Les Combes"),
            (0.455, "T8 Bruxelles"),
            (0.515, "T9 Speakers Corner"),
            (0.575, "T10 Pouhon"),
            (0.685, "T12-13 Fagnes"),
            (0.765, "T14-15 Stavelot"),
            (0.945, "T18-19 Bus Stop Chicane"),
        ],
    ),
    (
        ("monza",),
        [
            (0.185, "T1-2 Variante del Rettifilo"),
            (0.385, "T4-5 Variante della Roggia"),
            (0.505, "T6 Lesmo 1"),
            (0.575, "T7 Lesmo 2"),
            (0.745, "T8-10 Variante Ascari"),
            (0.905, "T11 Parabolica (Alboreto)"),
        ],
    ),
    (
        ("imola", "enzo e dino"),
        [
            (0.175, "T2-4 Tamburello"),
            (0.285, "T5-6 Villeneuve"),
            (0.365, "T7 Tosa"),
            (0.475, "T9 Piratella"),
            (0.585, "T11-12 Acque Minerali"),
            (0.715, "T14-15 Variante Alta"),
            (0.865, "T17-18 Rivazza"),
        ],
    ),
    (
        ("silverstone",),
        [
            (0.085, "T1 Abbey"),
            (0.165, "T3-4 Village / The Loop"),
            (0.275, "T6 Brooklands"),
            (0.315, "T7 Luffield"),
            (0.455, "T9 Copse"),
            (0.585, "T10-14 Maggotts / Becketts"),
            (0.775, "T15 Stowe"),
            (0.905, "T16-18 Vale / Club"),
        ],
    ),
    (
        ("red_bull", "redbull", "spielberg"),
        [
            (0.135, "T1 Niki Lauda Kurve"),
            (0.355, "T3 Remus"),
            (0.515, "T4 Rauch"),
            (0.665, "T6-7 Würth Kurve"),
            (0.835, "T9 Rindt"),
            (0.915, "T10 Red Bull Mobile"),
        ],
    ),
    (
        ("nurburgring", "nuerburgring"),
        [
            (0.120, "T1 Yokohama-S"),
            (0.215, "T3-4 Mercedes-Arena"),
            (0.335, "T5-6 Valvoline / Ford"),
            (0.435, "T7 Dunlop-Kehre"),
            (0.575, "T8-9 Schumacher-S"),
            (0.735, "T11 Bit-Kurve"),
            (0.845, "T13-14 NGK-Schikane"),
            (0.925, "T15 Coca-Cola-Kurve"),
        ],
    ),
    (
        ("suzuka",),
        [
            (0.115, "T1-2 First Curve"),
            (0.245, "T3-6 S Curves"),
            (0.375, "T8-9 Degner"),
            (0.495, "T11 Hairpin"),
            (0.665, "T13-14 Spoon Curve"),
            (0.845, "T15 130R"),
            (0.925, "T16-17 Casio Triangle"),
        ],
    ),
    (
        ("le_mans", "lemans", "sarthe"),
        [
            (0.055, "Dunlop Chicane"),
            (0.145, "Tertre Rouge"),
            (0.305, "Daytona Chicane (Mulsanne 1)"),
            (0.445, "Michelin Chicane (Mulsanne 2)"),
            (0.565, "Mulsanne Corner"),
            (0.715, "Indianapolis"),
            (0.765, "Arnage"),
            (0.875, "Porsche Curves"),
            (0.955, "Ford Chicanes"),
        ],
    ),
]


def lookup_corner_name(
    track_id: str,
    track_name: str,
    apex_pct: float,
    index_1based: int,
    used_names: Optional[set[str]] = None,
) -> str:
    haystack = f"{track_id} {track_name}".lower()
    for aliases, corners in TRACK_CORNER_CATALOG:
        if any(alias in haystack for alias in aliases):
            best_name = None
            best_diff = 0.045  # within 4.5% of lap distance
            for ref_pct, cname in corners:
                if used_names and cname in used_names:
                    continue
                diff = abs(apex_pct - ref_pct)
                if diff < best_diff:
                    best_diff = diff
                    best_name = cname
            if best_name:
                if used_names is not None:
                    used_names.add(best_name)
                return best_name
            break
    return f"Kurve {index_1based}"
