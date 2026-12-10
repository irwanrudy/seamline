from seamline.features import select_pairs
from seamline.photos.exif import PhotoMeta


def grid(rows, cols, step_deg=0.0003):
    return [PhotoMeta(path=f"{r}_{c}.jpg", lat=-6.2 + r * step_deg, lon=106.8 + c * step_deg)
            for r in range(rows) for c in range(cols)]


def test_far_fewer_than_all_pairs():
    m = grid(6, 6)
    pairs = select_pairs(m, k=6)
    assert len(pairs) < len(m) * (len(m) - 1) // 2 / 2
    assert all(i < j for i, j in pairs)


def test_neighbors_included():
    m = grid(3, 3)
    pairs = set(select_pairs(m, k=4))
    assert (0, 1) in pairs and (0, 3) in pairs and (4, 5) in pairs


def test_max_dist_limits():
    m = grid(1, 4, step_deg=0.001)  # ~110 m antar foto
    assert select_pairs(m, k=3, max_dist_m=50) == []
    assert (0, 1) in select_pairs(m, k=3, max_dist_m=150)


def test_no_gps_pairs_with_all():
    m = grid(1, 3) + [PhotoMeta(path="x.jpg")]
    pairs = set(select_pairs(m, k=1))
    assert {(0, 3), (1, 3), (2, 3)} <= pairs
