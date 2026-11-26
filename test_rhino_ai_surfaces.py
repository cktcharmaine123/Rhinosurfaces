"""Offline tests use geometry doubles; they do not replace testing in Rhino."""
import ast
import io
import json
import math
import time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request


class Vector:
    def __init__(self, x, y, z):
        self.X, self.Y, self.Z = x, y, z

    def Unitize(self):
        length = math.sqrt(self.X ** 2 + self.Y ** 2 + self.Z ** 2)
        if length == 0:
            return False
        self.X, self.Y, self.Z = self.X / length, self.Y / length, self.Z / length
        return True

    def __mul__(self, other):
        if isinstance(other, (float, int)):
            return Vector(self.X * other, self.Y * other, self.Z * other)
        return self.X * other.X + self.Y * other.Y + self.Z * other.Z

    def __add__(self, other):
        return Vector(self.X + other.X, self.Y + other.Y, self.Z + other.Z)

    def __sub__(self, other):
        return Vector(self.X - other.X, self.Y - other.Y, self.Z - other.Z)

    def __neg__(self):
        return Vector(-self.X, -self.Y, -self.Z)

    def __truediv__(self, value):
        return Vector(self.X / value, self.Y / value, self.Z / value)


class Point(Vector):
    def __add__(self, other):
        return Point(self.X + other.X, self.Y + other.Y, self.Z + other.Z)

    def DistanceTo(self, other):
        return math.sqrt((self.X - other.X) ** 2 + (self.Y - other.Y) ** 2 + (self.Z - other.Z) ** 2)


class Domain:
    def ParameterAt(self, t):
        return t


class Edge:
    def __init__(self, y=0, index=0, faces=(0,)):
        self.y, self.EdgeIndex, self.faces = y, index, faces
        self.Valence = "Naked" if len(faces) == 1 else "Interior"
        self.Domain = Domain()

    def PointAt(self, t):
        return Point(t, self.y, 0)

    def ClosestPoint(self, p):
        return True, max(0, min(1, p.X))

    def AdjacentFaces(self):
        return self.faces

    def DuplicateCurve(self):
        return Edge(self.y, self.EdgeIndex, self.faces)


class Curvature:
    def __init__(self, kappas=(0, 0), rotation=0):
        self.kappas, self.rotation = kappas, rotation

    def Direction(self, index):
        angle = self.rotation + index * math.pi / 2
        return Vector(math.cos(angle), math.sin(angle), 0)

    def Kappa(self, index):
        return self.kappas[index]


class Face:
    def __init__(self, normal=(0, 0, 1), kappas=(0, 0), rotation=0, exterior=False):
        self.normal, self.kappas = normal, kappas
        self.rotation, self.exterior = rotation, exterior

    def ClosestPoint(self, p):
        return True, p.X, p.Y

    def IsPointOnFace(self, u, v, tolerance):
        return "Exterior" if self.exterior else "Interior"

    def PointAt(self, u, v):
        return Point(u, v, 0)

    def NormalAt(self, u, v):
        return Vector(*self.normal)

    def CurvatureAt(self, u, v):
        return Curvature(self.kappas, self.rotation)


class Collection(list):
    @property
    def Count(self):
        return len(self)


class Brep:
    def __init__(self, face=None, edge=None):
        self.Faces = Collection([face or Face()])
        self.Edges = Collection([edge or Edge()])

    def DuplicateBrep(self):
        return self


def load_functions():
    source = Path(__file__).with_name("rhino_ai_surfaces.py").read_text()
    tree = ast.parse(source)
    functions = ast.Module(body=[node for node in tree.body if isinstance(node, ast.FunctionDef)],
                           type_ignores=[])
    namespace = {
        "math": math, "time": time, "json": json, "urllib": SimpleNamespace(request=urllib.request, error=urllib.error),
        "RG": SimpleNamespace(EdgeAdjacency=SimpleNamespace(Naked="Naked", Interior="Interior"),
                              PointFaceRelation=SimpleNamespace(Exterior="Exterior"),
                              PointContainment=SimpleNamespace(Unset="Unset", Inside="Inside",
                                                               Coincident="Coincident", Outside="Outside")),
        "Rhino": SimpleNamespace(RhinoApp=SimpleNamespace(Wait=lambda: None)),
        "sc": SimpleNamespace(escape_test=lambda _: False),
        "AGENT_RULES": "test rules", "LOFTS": {}, "CONTINUITY": {"G1": "Tangency"},
    }
    exec(compile(functions, "rhino_ai_surfaces.py", "exec"), namespace)
    return namespace


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.settings = {"continuity": "G1", "gap": 0.001, "angle": 0.1, "curvature": 0.001}

    def measure(self, first, second, a=None, b=None):
        return self.n["seam_measure"](a or Edge(), first, b or Edge(), second, self.settings, 17)

    def test_g1_coplanar_passes(self):
        report = self.measure(Face(), Face())
        self.assertTrue(report["passed"])
        self.assertEqual(report["angle_degrees"], 0)

    def test_g1_kink_fails(self):
        self.assertFalse(self.measure(Face(), Face(normal=(0, 1, 1)))["passed"])

    def test_opposite_orientation_is_not_a_kink(self):
        self.assertTrue(self.measure(Face(), Face(normal=(0, 0, -1)))["passed"])

    def test_positional_gap_fails(self):
        report = self.measure(Face(), Face(), b=Edge(y=0.005))
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["gap"], 0.005)

    def test_g2_detects_transverse_curvature_not_just_edge_curvature(self):
        self.settings["continuity"] = "G2"
        report = self.measure(Face(kappas=(0, 0)), Face(kappas=(0, 0.2)))
        self.assertFalse(report["passed"])
        self.assertAlmostEqual(report["curvature_tensor_error"], 0.2)

    def test_g2_tensor_handles_rotated_principal_frame(self):
        self.settings["continuity"] = "G2"
        report = self.measure(Face(kappas=(0.2, 0.2)), Face(kappas=(0.2, 0.2), rotation=0.7))
        self.assertTrue(report["passed"])

    def test_g2_tensor_handles_opposite_normals(self):
        self.settings["continuity"] = "G2"
        report = self.measure(Face(kappas=(0.2, 0.1)), Face(normal=(0, 0, -1), kappas=(-0.2, -0.1)))
        self.assertTrue(report["passed"])

    def test_singular_and_exterior_faces_cannot_pass(self):
        for face in (Face(normal=(0, 0, 0)), Face(exterior=True)):
            with self.subTest(face=face), self.assertRaises(ValueError):
                self.measure(Face(), face)

    def test_nonfinite_geometry_cannot_pass(self):
        self.settings["continuity"] = "G2"
        with self.assertRaises(ValueError):
            self.measure(Face(), Face(kappas=(float("nan"), 0)))
        with self.assertRaises(ValueError):
            self.measure(Face(), Face(normal=(float("nan"), 0, 1)))

    def test_uncovered_naked_edges_fail(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {}, {}, {}, self.settings)
        self.assertFalse(report["passed"])
        self.assertEqual(report["uncovered_edges"], [["p1_0", 0]])

    def test_periodic_same_face_seam_is_not_falsely_certified(self):
        output = {"p1_0": Brep(edge=Edge(faces=(0, 0)))}
        report = self.n["evaluate"](output, {}, {}, {}, self.settings)
        self.assertFalse(report["passed"])
        self.assertTrue(report["errors"])

    def test_reference_seam_is_checked_at_dense_resolution(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {"R1": Brep()}, {}, {}, self.settings)
        self.assertTrue(report["passed"])
        self.assertEqual(report["seams"][0]["samples_per_direction"], 257)

    def test_nearby_but_failing_seam_does_not_disappear(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {"R1": Brep(edge=Edge(y=0.005))}, {}, {}, self.settings)
        self.assertFalse(report["passed"])
        self.assertEqual(len(report["seams"]), 1)

    def test_limit_indeterminate_is_not_inside(self):
        curve = SimpleNamespace(Contains=lambda *args: "Unset")
        with self.assertRaises(ValueError):
            self.n["within_limit"](curve, Point(0, 0, 0), None, 0.001)

    def test_improving_residual_improves_score_with_same_failure_count(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {"R1": Brep(edge=Edge(y=0.005))}, {}, {}, self.settings)
        first = self.n["report_score"](report)
        report["seams"][0]["gap"] = 0.003
        second = self.n["report_score"](report)
        self.assertLess(second, first)
        self.assertEqual(second[0], first[0])

    def test_untrusted_operations_are_not_executed(self):
        plan = {"operations": [{"id": "evil", "op": "python", "code": "raise Exception()"}]}
        with self.assertRaisesRegex(ValueError, "Unsupported operation"):
            self.n["execute_plan"](plan, {"A": Edge()}, {}, "G1", 0.001)

    def test_invalid_values_are_rejected(self):
        for value in (True, "12", float("nan"), float("inf"), -1, 101):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.n["finite_number"](value, 0, 100)
        self.assertEqual(self.n["finite_number"](12, 0, 100), 12)
        with self.assertRaises(ValueError):
            self.n["boolean"]({"closed": "false"}, "closed")

    def test_blend_cannot_use_internal_edge(self):
        brep = Brep(edge=Edge(faces=(0, 1)))
        with self.assertRaisesRegex(ValueError, "naked edges"):
            self.n["edge_reference"]({"brep": "R1", "edge": 0}, {"R1": brep})

    def test_ai_response_parsing_and_header_key(self):
        plan = {"operations": [{"id": "p", "op": "planar", "curves": ["A"]}],
                "interpretation": "test", "design_assessment": "test"}
        result = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(plan)}}]}
        with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(result).encode())) as call:
            self.assertEqual(self.n["request_plan"]("private-test-key", "deepseek-v4-pro", {}), plan)
            request = call.call_args.args[0]
            self.assertEqual(call.call_args.kwargs["timeout"], 180)
            self.assertNotIn("private-test-key", request.full_url)
            self.assertEqual(request.full_url, "https://api.deepseek.com/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer private-test-key")
            payload = json.loads(request.data)
            self.assertEqual(payload["model"], "deepseek-v4-pro")
            self.assertEqual(payload["response_format"], {"type": "json_object"})
            self.assertEqual(payload["thinking"], {"type": "disabled"})
            self.assertFalse(payload["stream"])
            self.assertEqual(payload["max_tokens"], 8192)
            self.assertEqual([m["role"] for m in payload["messages"]], ["system", "user"])
            self.assertNotIn("private-test-key", request.data.decode())

    def test_review_cannot_accept_failed_checks_even_if_text_is_entered(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {}, {}, {}, self.settings)
        answers = iter(["SkipZebra", "Accept"])
        removed = []
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: next(answers))
        self.n["preview"] = lambda *args: []
        self.n["remove_preview"] = lambda ids: removed.append(True)
        self.assertEqual(self.n["review_candidate"]({}, report), ("stop", None))
        self.assertEqual(removed, [True])

    def test_review_cannot_accept_pass_without_zebra(self):
        report = self.n["evaluate"]({"p1_0": Brep()}, {"R1": Brep()}, {}, {}, self.settings)
        answers = iter(["SkipZebra", "Accept"])
        removed = []
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: next(answers))
        self.n["preview"] = lambda *args: []
        self.n["remove_preview"] = lambda ids: removed.append(True)
        self.assertEqual(self.n["review_candidate"]({}, report), ("stop", None))
        self.assertEqual(removed, [True])

    def test_agent_rebuilds_using_measurement_feedback(self):
        requests, constructions, reviews = [], [], []
        self.n["local_alternatives"] = lambda *args: []
        self.n["collect_inputs"] = lambda: ({"A": Edge()}, {}, {"A": "Section"}, {})
        self.n["summary"] = lambda curve: {"points": []}
        self.n["inventory"] = lambda breps: {}
        self.n["os"] = SimpleNamespace(environ={"DEEPSEEK_API_KEY": "offline-test"})
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.001, ModelUnitSystem="mm")
        answers = iter(["G1", "LocalFirst", "deepseek-v4-pro", "Yes", "Build"])
        self.n["rs"] = SimpleNamespace(
            StringBox=lambda *args: "Make a smooth surface", GetString=lambda *args: next(answers),
            GetReal=lambda *args: args[1], GetInteger=lambda *args: 180 if "Network timeout" in args[0] else 3)
        self.n["print"] = lambda *args, **kwargs: None
        def request(key, model, context, timeout):
            requests.append(json.loads(json.dumps(context)))
            return {"operations": [{"id": "p{}".format(len(requests)), "op": "planar"}],
                    "interpretation": "test", "design_assessment": "test"}
        def construct(*args):
            constructions.append(args[0])
            return {"p": Brep()}, {"p": Brep()}
        def evaluate(*args):
            passed = len(constructions) > 1
            return {"passed": passed, "seams": [], "failures": 0 if passed else 1}
        self.n["request_plan"], self.n["execute_plan"] = request, construct
        self.n["evaluate"] = evaluate
        self.n["report_score"] = lambda report: (report["failures"], 0)
        self.n["review_alternatives"] = lambda candidates, *args: (reviews.append(min(candidates, key=lambda c: self.n["report_score"](c[2]))[2]) or "stop", None)
        self.n["agent_main"]()
        self.assertEqual(len(constructions), 3)
        self.assertEqual(len(reviews), 1)
        self.assertTrue(reviews[0]["passed"])
        self.assertFalse(requests[1]["feedback"][0]["report"]["passed"])
        self.assertEqual(requests[0]["settings"]["continuity"], requests[1]["settings"]["continuity"])
        self.assertEqual(requests[0]["settings"]["movement_preference"], requests[1]["settings"]["movement_preference"])
        self.assertGreater(requests[1]["settings"]["movement_target"], requests[0]["settings"]["movement_target"])

    def test_empty_and_malformed_deepseek_plans_are_rejected(self):
        for content in ("", "   ", None, "not JSON", "{}", "[]"):
            result = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
            with self.subTest(content=content), patch.object(
                    urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(result).encode())):
                with self.assertRaises(ValueError):
                    self.n["request_plan"]("test", "deepseek-v4-pro", {})

    def test_truncated_plan_is_rejected_even_when_json_is_valid(self):
        plan = {"operations": [{"id": "p", "op": "planar", "curves": ["A"]}],
                "interpretation": "test", "design_assessment": "test"}
        for reason in ("length", "content_filter", "tool_calls"):
            result = {"choices": [{"finish_reason": reason, "message": {"content": json.dumps(plan)}}]}
            with self.subTest(reason=reason), patch.object(
                    urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(result).encode())):
                with self.assertRaisesRegex(ValueError, "did not complete"):
                    self.n["request_plan"]("test", "deepseek-v4-pro", {})

    def test_deepseek_http_error_does_not_expose_key(self):
        error = urllib.error.HTTPError("https://api.deepseek.com/chat/completions", 401,
                                       "private-test-key", {}, None)
        with patch.object(urllib.request, "urlopen", side_effect=error):
            with self.assertRaisesRegex(RuntimeError, "DeepSeek request failed.*401") as raised:
                self.n["request_plan"]("private-test-key", "deepseek-v4-pro", {})
        self.assertNotIn("private-test-key", str(raised.exception))

    def test_deepseek_network_failure_is_reported(self):
        with patch.object(urllib.request, "urlopen", side_effect=urllib.error.URLError("connection refused")):
            with self.assertRaisesRegex(RuntimeError, "DeepSeek connection failed"):
                self.n["request_plan"]("test", "deepseek-v4-pro", {})
        for error in (TimeoutError(), urllib.error.URLError(TimeoutError("timed out"))):
            with self.subTest(error=error), patch.object(urllib.request, "urlopen", side_effect=error):
                with self.assertRaisesRegex(TimeoutError, "DeepSeek timed out"):
                    self.n["request_plan"]("test", "deepseek-v4-pro", {})

    def test_incomplete_ai_response_is_rejected(self):
        with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(b'{}')):
            with self.assertRaises(ValueError):
                self.n["request_plan"]("test", "deepseek-v4-pro", {})


class FakeNurbs:
    """Cubic patch whose cross direction U has rows at CROSS; seam is row 0."""
    CROSS = [0.0, 0.05 / 3, 0.05, 0.1, 0.5, 1.0]

    def __init__(self, point, along=4):
        self.grid = [[point(c, v) for v in range(along)] for c in self.CROSS]
        self.KnotsU = [0, 0, 0, 0.05, 0.1, 1, 1, 1]
        self.KnotsV = [0, 0, 0, 1, 1, 1]
        self.Points = self

    @property
    def CountU(self):
        return len(self.grid)

    @property
    def CountV(self):
        return len(self.grid[0])

    def Degree(self, direction):
        return 3

    def GetControlPoint(self, u, v):
        return SimpleNamespace(Location=self.grid[u][v])

    def SetControlPoint(self, u, v, control):
        self.grid[u][v] = control.Location
        return True

    def ToBrep(self):
        return SimpleNamespace(IsValid=True, surface=self)


def close(a, b):
    return abs(a.X - b.X) < 1e-9 and abs(a.Y - b.Y) < 1e-9 and abs(a.Z - b.Z) < 1e-9


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.n["RG"].Point3d = Point
        self.n["RG"].ControlPoint = lambda p: SimpleNamespace(Location=p)
        self.n["align_matching_knots"] = lambda *args: None
        self.n["edge_reference"] = lambda spec, breps: (None, SimpleNamespace(EdgeIndex=spec["edge"]))
        self.floor = FakeNurbs(lambda c, v: Point(v, -10 * c, 0))
        self.wall = FakeNurbs(lambda c, v: Point(v, 0, 10 * c))
        surfaces = {"floor": self.floor, "wall": self.wall}
        self.n["matching_surface"] = lambda brep, edge, width, continuity: (surfaces[brep], 0, 0)
        self.breps = {"floor": "floor", "wall": "wall"}

    def match(self, continuity, both=True):
        return self.n["match_surfaces"]({"brep": "floor", "edge": 0}, {"brep": "wall", "edge": 0},
                                        self.breps, continuity, both)

    def derivatives(self, surface, i):
        f, k, l = self.n["derivative_factors"](surface, 0, 0)
        p, q, t = (surface.grid[r][i] for r in range(3))
        return (q - p) * f, (t - q) * l - (q - p) * k

    def test_derivative_factors_match_clamped_cubic_formulas(self):
        f, k, l = self.n["derivative_factors"](self.floor, 0, 0)
        self.assertAlmostEqual(f, 3 / 0.05)
        self.assertAlmostEqual(k, 6 / 0.05 ** 2)
        self.assertAlmostEqual(l, 6 / (0.05 * 0.1))

    def test_unclamped_knots_are_rejected(self):
        self.floor.KnotsU = [0, 0.01, 0.02, 0.05, 0.1, 1, 1, 1]
        with self.assertRaisesRegex(ValueError, "clamped"):
            self.n["derivative_factors"](self.floor, 0, 0)

    def test_g1_matching_produces_opposite_cross_derivatives(self):
        far = [row[:] for row in self.floor.grid[2:]]
        changed = self.match("G1")
        self.assertEqual(set(changed), {"floor", "wall"})
        for i in range(4):
            self.assertTrue(close(self.floor.grid[0][i], self.wall.grid[0][i]))
            da, _ = self.derivatives(self.floor, i)
            db, _ = self.derivatives(self.wall, i)
            self.assertTrue(close(da, -db))
        self.assertEqual(self.floor.grid[2:], far)

    def test_g2_matching_equalizes_second_derivatives_and_keeps_far_rows(self):
        far_floor, far_wall = [r[:] for r in self.floor.grid[3:]], [r[:] for r in self.wall.grid[3:]]
        self.match("G2")
        for i in range(4):
            da, sa = self.derivatives(self.floor, i)
            db, sb = self.derivatives(self.wall, i)
            self.assertTrue(close(da, -db))
            self.assertTrue(close(sa, sb))
        self.assertEqual(self.floor.grid[3:], far_floor)
        self.assertEqual(self.wall.grid[3:], far_wall)

    def test_one_sided_match_leaves_target_unchanged(self):
        original = [r[:] for r in self.wall.grid]
        changed = self.match("G1", both=False)
        self.assertEqual(set(changed), {"floor"})
        self.assertEqual(self.wall.grid, original)
        for i in range(4):
            self.assertTrue(close(self.floor.grid[0][i], self.wall.grid[0][i]))
            da, _ = self.derivatives(self.floor, i)
            db, _ = self.derivatives(self.wall, i)
            self.assertTrue(close(da, -db))

    def test_reversed_edge_direction_is_detected(self):
        self.wall.grid = [list(reversed(row)) for row in self.wall.grid]
        self.match("G1")
        for i in range(4):
            self.assertTrue(close(self.floor.grid[0][i], self.wall.grid[0][3 - i]))

    def test_invalid_width_is_rejected(self):
        for width in (0, 0.5, float("nan"), True):
            with self.subTest(width=width), self.assertRaises(ValueError):
                self.n["match_surfaces"]({"brep": "floor", "edge": 0}, {"brep": "wall", "edge": 0},
                                         self.breps, "G1", True, width)


class BoundaryAndNetworkTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.n["print"] = lambda *args, **kwargs: None
        self.settings = {"continuity": "G1", "gap": 0.001, "angle": 0.1, "curvature": 0.001,
                         "movement_preference": 0.001, "movement_hard_max": None}

    def boundary_report(self, role, hard_max=None):
        self.settings["movement_hard_max"] = hard_max
        return self.n["evaluate"]({"p1_0": Brep(edge=Edge(y=0.005))}, {}, {"A": Edge(y=0)},
                                  {"A": role}, self.settings)

    def test_adjustable_boundary_soft_preference_is_not_a_failure(self):
        report = self.boundary_report("AdjustableBoundary")
        self.assertTrue(report["passed"])
        self.assertTrue(report["above_preferred_movement"])
        self.assertAlmostEqual(report["boundary_max_deviation"], 0.005)

    def test_fixed_boundary_and_hard_maximum_are_enforced(self):
        self.assertFalse(self.boundary_report("Boundary")["passed"])
        self.assertFalse(self.boundary_report("AdjustableBoundary", 0.002)["passed"])
        self.assertTrue(self.boundary_report("AdjustableBoundary", 0.01)["passed"])

    def test_disconnecting_connected_inputs_cannot_evade_seams(self):
        self.settings["component_limit"] = 1
        output = {"p1_0": Brep(edge=Edge(y=0)), "p2_0": Brep(edge=Edge(y=5))}
        report = self.n["evaluate"](output, {}, {"A": Edge(y=0), "B": Edge(y=5)},
                                    {"A": "AdjustableBoundary", "B": "AdjustableBoundary"}, self.settings)
        self.assertFalse(report["passed"])
        self.assertEqual(report["output_components"], 2)
        seam = {"first": ["p1_0", 0], "second": ["p2_0", 0], "passed": True}
        self.assertEqual(self.n["output_components"](output, {}, [seam]), 1)

    def test_input_boundary_connectivity_groups(self):
        touching = {("A", "B")}
        self.n["RG"].Intersect = SimpleNamespace(Intersection=SimpleNamespace(
            CurveCurve=lambda a, b, *args: Collection([1] if (a, b) in touching else [])))
        curves = {"A": "A", "B": "B", "C": "C"}
        roles = {"A": "AdjustableBoundary", "B": "Boundary", "C": "AdjustableBoundary"}
        self.assertEqual(self.n["input_component_limit"](curves, roles, 0.001), 2)
        self.n["RG"].Intersect.Intersection.CurveCurve = lambda *args: None
        with self.assertRaises(ValueError):
            self.n["input_component_limit"](curves, roles, 0.001)

    def run_network(self, outcomes, answer):
        calls, prompts = [], []
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: prompts.append(args[0]) or answer)
        def action(seconds):
            calls.append(seconds)
            outcome = outcomes[len(calls) - 1]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome
        return calls, prompts, action

    def test_timeout_retry_requires_approval_and_is_capped(self):
        calls, prompts, action = self.run_network([TimeoutError("t")], "No")
        with self.assertRaises(TimeoutError):
            self.n["network_request"](action, 180)
        self.assertEqual((len(calls), len(prompts)), (1, 1))
        self.assertIn("charges", prompts[0])
        calls, _, action = self.run_network([TimeoutError("t"), "ok"], "Yes")
        self.assertEqual(self.n["network_request"](action, 240), "ok")
        self.assertEqual(calls, [240, 240])
        calls, _, action = self.run_network([TimeoutError("t"), TimeoutError("t"), "never"], "Yes")
        with self.assertRaises(TimeoutError):
            self.n["network_request"](action, 180)
        self.assertEqual(len(calls), 2)

    def test_non_timeout_failures_and_cancellation_are_not_retried(self):
        calls, prompts, action = self.run_network([RuntimeError("auth")], "Yes")
        with self.assertRaises(RuntimeError):
            self.n["network_request"](action, 180)
        self.assertEqual((len(calls), prompts), (1, []))
        self.n["sc"].escape_test = lambda _: True
        calls, _, action = self.run_network(["ok"], "Yes")
        with self.assertRaises(InterruptedError):
            self.n["network_request"](action, 180)
        self.assertEqual(calls, [])

    def test_connection_check_sends_tiny_request_without_geometry(self):
        self.n["os"] = SimpleNamespace(environ={"DEEPSEEK_API_KEY": "offline-test"})
        answers = iter(["deepseek-v4-pro", "Yes"])
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: next(answers), GetInteger=lambda *args: 60)
        result = {"choices": [{"finish_reason": "stop", "message": {"content": '{"ok": true}'}}]}
        with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(result).encode())) as call:
            self.n["connection_check"]()
        payload = json.loads(call.call_args.args[0].data)
        self.assertEqual(call.call_args.kwargs["timeout"], 60)
        self.assertEqual(payload["max_tokens"], 64)
        self.assertNotIn("points", json.dumps(payload["messages"]))
        answers = iter(["deepseek-v4-pro", "No"])
        with patch.object(urllib.request, "urlopen") as call:
            self.n["connection_check"]()
        call.assert_not_called()

    def test_specific_http_failures_are_explained(self):
        for code, text in ((402, "balance"), (404, "Model"), (429, "Rate limit"), (503, "busy")):
            error = urllib.error.HTTPError("https://api.deepseek.com", code, "secret", {}, None)
            with self.subTest(code=code), patch.object(urllib.request, "urlopen", side_effect=error):
                with self.assertRaisesRegex(RuntimeError, text):
                    self.n["request_plan"]("secret-key", "deepseek-v4-pro", {})

    def test_network_failure_preserves_best_candidate_with_adjustable_boundary(self):
        reviews, requests = [], []
        self.n["local_alternatives"] = lambda *args: []
        self.n["collect_inputs"] = lambda: ({"A": Edge()}, {}, {"A": "Use"}, {})
        self.n["summary"] = lambda curve: {"points": []}
        self.n["inventory"] = lambda breps: {}
        self.n["os"] = SimpleNamespace(environ={"DEEPSEEK_API_KEY": "offline-test"})
        self.n["Rhino"].RhinoMath = SimpleNamespace(UnitScale=lambda a, b: 0.001)
        self.n["Rhino"].UnitSystem = SimpleNamespace(Millimeters="mm")
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.0001, ModelUnitSystem="m")
        answers = iter(["G1", "LocalFirst", "deepseek-v4-pro", "Yes", "Build"])
        self.n["rs"] = SimpleNamespace(
            StringBox=lambda *args: "Brief", GetString=lambda *args: next(answers),
            GetReal=lambda *args: args[1], GetInteger=lambda *args: 180 if "Network timeout" in args[0] else 3)
        def request(key, model, context, timeout):
            requests.append(context["settings"])
            if len(requests) > 1:
                raise RuntimeError("DeepSeek request failed (HTTP 503).")
            return {"operations": [{"id": "p", "op": "planar"}], "interpretation": "t", "design_assessment": "t"}
        self.n["request_plan"] = request
        self.n["execute_plan"] = lambda *args: ({"p": Brep()}, {"p": Brep()})
        self.n["evaluate"] = lambda *args: {"passed": False, "seams": [], "failures": 1}
        self.n["repair_seams"] = lambda output, refs, curves, roles, settings, report: (output, report)
        self.n["report_score"] = lambda report: (1, 0, 0)
        self.n["review_alternatives"] = lambda candidates, *args: (reviews.append(min(candidates, key=lambda c: self.n["report_score"](c[2]))[2]) or "stop", None)
        self.n["agent_main"]()
        self.assertEqual(len(reviews), 1)
        self.assertAlmostEqual(requests[0]["movement_preference"], 0.001)
        self.assertIsNone(requests[0]["movement_hard_max"])


class LocalFirstTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.n["print"] = lambda *args, **kwargs: None
        self.settings = {"continuity": "G1", "gap": 0.001, "angle": 0.1, "curvature": 0.001,
                         "movement_preference": 1, "movement_hard_max": None, "movement_target": 1}
        self.curves = {"A": SimpleNamespace(IsClosed=True, IsPlanar=lambda _: True),
                       "B": SimpleNamespace(IsClosed=True, IsPlanar=lambda _: True)}
        self.roles = {name: "AdjustableBoundary" for name in self.curves}
        self.n["report_score"] = lambda r: (0 if r["passed"] else 1, r.get("error", 1), 0)

    def test_fallback_only_when_direct_construction_produces_no_surfaces(self):
        calls = []
        def construct(plan, *args):
            calls.append(plan)
            if len(calls) == 1:
                raise ValueError("not coplanar")
            return {"p": Brep()}, {}
        self.n["execute_plan"] = construct
        self.n["evaluate"] = lambda *args: {"passed": True}
        self.assertTrue(self.n["local_candidate"](self.curves, {}, self.roles, self.settings)[1]["passed"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(calls[1]["operations"]), 2)
        calls.clear()
        self.n["execute_plan"] = lambda plan, *args: (calls.append(plan) or {"p": Brep()}, {})
        self.n["evaluate"] = lambda *args: {"passed": False}
        self.n["repair_seams"] = lambda output, refs, curves, roles, settings, report: (output, report)
        self.n["local_candidate"](self.curves, {}, self.roles, self.settings)
        self.assertEqual(len(calls), 1)

    def test_local_matching_rechecks_and_stops_on_pass(self):
        repairs = []
        self.n["execute_plan"] = lambda *args: ({"p": Brep()}, {})
        self.n["evaluate"] = lambda *args: {"passed": False}
        def repair(output, refs, curves, roles, settings, report):
            repairs.append(settings["movement_target"])
            return output, {"passed": True}
        self.n["repair_seams"] = repair
        result = self.n["local_candidate"](self.curves, {}, self.roles, self.settings)
        self.assertTrue(result[1]["passed"])
        self.assertEqual(repairs, [1])

    def setup_agent(self, local):
        self.n["collect_inputs"] = lambda: ({"A": Edge()}, {}, {"A": "Section"}, {})
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.001, ModelUnitSystem="mm")
        self.n["local_alternatives"] = lambda *args: [("Local option", local[0], local[1])] if local else []
        self.n["report_score"] = lambda report: (0 if report["passed"] else 1, 0)
        self.n["rs"] = SimpleNamespace(StringBox=lambda *args: "intent", GetString=lambda *args: "LocalFirst" if "starting method" in args[0] else "G1",
                                        GetReal=lambda *args: args[1], GetInteger=lambda *args: 6)
        self.n["summary"] = lambda *args: {}
        self.n["inventory"] = lambda *args: {}

    def test_local_pass_requires_no_key_and_no_ai_request(self):
        self.setup_agent(({"p": Brep()}, {"passed": True}))
        reviews = []
        self.n["review_alternatives"] = lambda *args: (reviews.append(args) or "stop", None)
        self.n["connection_settings"] = lambda: self.fail("Connection setup must not run")
        self.n["request_plan"] = lambda *args: self.fail("No AI request allowed")
        self.n["agent_main"]()
        self.assertEqual(len(reviews), 1)

    def test_ai_gets_existing_surfaces_as_guidance_and_stops_after_two_unfinished_responses(self):
        self.setup_agent(({"p": Brep()}, {"passed": False}))
        self.n["connection_settings"] = lambda: ("test", "model", 180)
        answers = iter(["G1", "LocalFirst", "Yes"])
        self.n["rs"].GetString = lambda *args: next(answers)
        requests, reviews = [], []
        def request(key, model, context, seconds):
            requests.append(context)
            raise ValueError("DeepSeek did not complete the plan: response token limit reached")
        self.n["request_plan"] = request
        self.n["review_alternatives"] = lambda *args: (reviews.append(args) or "stop", None)
        self.n["agent_main"]()
        self.assertEqual(len(requests), 2)
        self.assertEqual(len(reviews), 1)
        self.assertIn("local_candidate_guidance", requests[0]["feedback"][0])
        self.assertIn("shorter", requests[1]["feedback"][-1]["instruction"])

    def test_open_edges_use_direct_edge_surface_construction(self):
        calls = []
        self.curves = {"A": SimpleNamespace(IsClosed=False), "B": SimpleNamespace(IsClosed=False)}
        self.n["execute_plan"] = lambda plan, *args: (calls.append(plan) or {"p": Brep()}, {})
        self.n["evaluate"] = lambda *args: {"passed": True}
        self.n["local_candidate"](self.curves, {}, self.roles, self.settings)
        self.assertEqual(calls[0]["operations"][0]["op"], "edge_surface")

    def test_nonplanar_segment_fallback_does_not_change_original_curves_or_constraints(self):
        curve = SimpleNamespace(IsClosed=True, IsPlanar=lambda _: False, DuplicateSegments=lambda: [Edge(), Edge(), Edge()])
        curves, roles = {"A": curve}, {"A": "AdjustableBoundary"}
        calls, checked = [], []
        def execute(plan, working, *args):
            calls.append(plan)
            if len(calls) == 1:
                raise ValueError("nonplanar")
            self.assertEqual(len(working), 4)
            return {"p": Brep()}, {}
        self.n["execute_plan"] = execute
        self.n["evaluate"] = lambda output, refs, original, roles, settings: (checked.append(original) or {"passed": True})
        self.n["local_candidate"](curves, {}, roles, self.settings)
        self.assertEqual(set(curves), {"A"})
        self.assertIs(checked[0], curves)
        self.assertEqual(calls[1]["operations"][0]["op"], "edge_surface")

    def test_compact_feedback_keeps_failures_without_mutating_reports(self):
        report = {"seams": [{"passed": True}, {"passed": False}], "constraints": [{"passed": False}]}
        compact = self.n["compact_context"]({"feedback": [{"report": report}], "best_candidate_guidance": {"p": {}}})
        result = compact["feedback"][0]["report"]
        self.assertEqual(result["passing_seam_count"], 1)
        self.assertEqual(result["seams"], [{"passed": False}])
        self.assertEqual(len(report["seams"]), 2)
        self.assertIn("p", compact["best_candidate_guidance"])

    def test_finish_reason_explains_length_limit(self):
        response = {"choices": [{"finish_reason": "length", "message": {"content": "{}"}}]}
        with patch.object(urllib.request, "urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
            with self.assertRaisesRegex(ValueError, "response token limit reached"):
                self.n["request_plan"]("test", "model", {})


class TestPlane:
    def ClosestPoint(self, point):
        return Point(point.X, point.Y, 0)

    def DistanceTo(self, point):
        return point.Z

    def ClosestParameter(self, point):
        return True, point.X, point.Y

    def PointAt(self, u, v):
        return Point(u, v, 0)


class CircleEdge(Edge):
    def __init__(self, radius, index=0):
        super().__init__(index=index)
        self.radius, self.IsClosed = radius, True

    def PointAt(self, t):
        return Point(self.radius * math.cos(2 * math.pi * t), self.radius * math.sin(2 * math.pi * t), 0)

    def ClosestPoint(self, point):
        return True, (math.atan2(point.Y, point.X) / (2 * math.pi)) % 1

    def TryGetPlane(self, tolerance):
        return True, TestPlane()

    def Contains(self, point, plane, tolerance):
        delta = math.hypot(point.X, point.Y) - self.radius
        return "Coincident" if abs(delta) <= tolerance else "Inside" if delta < 0 else "Outside"


class AnnularFace(Face):
    def __init__(self, inner, outer):
        super().__init__()
        self.inner, self.outer = inner, outer

    def Domain(self, direction):
        return SimpleNamespace(ParameterAt=lambda t: -self.outer + 2 * self.outer * t)

    def IsPointOnFace(self, u, v, tolerance):
        radius = math.hypot(u, v)
        return "Exterior" if radius < self.inner - tolerance or radius > self.outer + tolerance else "Interior"

    def IsPlanar(self, tolerance):
        return True


class OpeningTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.n["print"] = lambda *args, **kwargs: None
        self.n["RG"].Intersect = SimpleNamespace(Intersection=SimpleNamespace(BrepPlane=lambda *args: (False, [], [])))
        self.curves = {"A": CircleEdge(3), "B": CircleEdge(1)}
        self.roles = {"A": "OuterBoundary", "B": "Opening"}
        self.settings = {"continuity": "G1", "gap": 0.001, "angle": 0.1, "curvature": 0.001,
                         "movement_preference": 1, "movement_hard_max": None, "movement_target": 1}
        self.ring = Brep(face=AnnularFace(1, 3))
        self.ring.Edges = Collection([CircleEdge(3), CircleEdge(1, 1)])

    def test_relationships_require_outer_and_describe_empty_connected_region(self):
        relation = self.n["curve_relationships"](self.curves, self.roles)
        self.assertEqual(relation["empty_openings"], ["B"])
        self.assertTrue(relation["connected_assembly"])
        self.assertIn("never cap", relation["interpretation"])
        with self.assertRaisesRegex(ValueError, "exactly one OuterBoundary"):
            self.n["curve_relationships"]({"B": self.curves["B"]}, {"B": "Opening"})
        self.assertEqual(self.n["input_component_limit"](self.curves, self.roles, 0.001), 1)

    def test_valid_connected_ring_passes_and_opening_is_empty(self):
        report = self.n["evaluate"]({"ring": self.ring}, {}, self.curves, self.roles, self.settings)
        self.assertTrue(report["passed"], report)
        opening = next(c for c in report["constraints"] if c["role"] == "OpeningRegion")
        self.assertEqual(opening["filled_samples"], 0)

    def test_cap_cannot_pass_even_with_matching_boundary_edges(self):
        cap = Brep(face=AnnularFace(0, 3))
        cap.Edges = self.ring.Edges
        report = self.n["evaluate"]({"cap": cap}, {}, self.curves, self.roles, self.settings)
        self.assertFalse(report["passed"])
        opening = next(c for c in report["constraints"] if c["role"] == "OpeningRegion")
        self.assertGreater(opening["filled_samples"], 0)

    def test_separate_filled_shapes_are_not_a_connected_surround(self):
        outer_cap = Brep(face=AnnularFace(0, 3), edge=CircleEdge(3))
        inner_cap = Brep(face=AnnularFace(0, 1), edge=CircleEdge(1))
        settings = {**self.settings, "component_limit": 2}
        report = self.n["evaluate"]({"outer_cap": outer_cap, "inner_cap": inner_cap}, {}, self.curves, self.roles, settings)
        self.assertFalse(report["passed"])
        self.assertEqual(report["output_components"], 2)
        self.assertTrue(any("disconnected" in error for error in report["errors"]))

    def test_surfaces_outside_outer_perimeter_are_rejected(self):
        face = Brep(face=AnnularFace(1, 5))
        self.assertFalse(self.n["perimeter_check"](self.curves["A"], {"p": face}, 0.001)["passed"])

    def test_unknown_opening_containment_cannot_pass(self):
        self.curves["B"].Contains = lambda *args: "Unset"
        report = self.n["evaluate"]({"ring": self.ring}, {}, self.curves, self.roles, self.settings)
        self.assertFalse(report["passed"])
        self.assertTrue(any("Opening containment" in error for error in report["errors"]))

    def test_local_opening_flow_never_falls_back_to_independent_caps(self):
        plans = []
        def construct(plan, *args):
            plans.append(plan)
            raise ValueError("unsupported surround layout")
        self.n["execute_plan"] = construct
        self.n["local_candidate"](self.curves, {}, self.roles, self.settings)
        self.assertEqual(len(plans), 1)
        self.assertEqual(plans[0]["operations"][0]["op"], "surround")
        self.assertEqual(plans[0]["operations"][0]["opening"], "B")

    def test_surround_operation_receives_limit_and_sections(self):
        self.curves.update({"C": Edge(), "D": Edge(), "E": CircleEdge(2)})
        self.roles.update({"C": "StraightSection", "D": "Section", "E": "CurvedLimit"})
        calls = []
        self.n["execute_plan"] = lambda plan, *args: (calls.append(plan) or {"ring": self.ring}, {})
        self.n["evaluate"] = lambda *args: {"passed": True}
        self.n["report_score"] = lambda *args: (0, 0, 0)
        self.n["local_candidate"](self.curves, {}, self.roles, self.settings)
        operation = calls[0]["operations"][0]
        self.assertEqual(operation["limit"], "E")
        self.assertEqual(operation["sections"], ["C", "D"])

    def test_surround_allowlisted_execution_dispatch(self):
        output = Brep()
        output.IsValid = True
        captured = []
        self.n["surrounding_patches"] = lambda *args: captured.append(args) or [output]
        plan = {"operations": [{"op": "surround", "id": "ring", "outer": "A", "opening": "B", "sections": [], "points": 24}]}
        candidate, _ = self.n["execute_plan"](plan, self.curves, {}, "G1", 0.001)
        self.assertEqual(set(candidate), {"ring_0"})
        self.assertEqual(len(captured), 1)
        self.assertIsNone(captured[0][2])

    def test_surround_point_count_is_bounded_and_integer(self):
        for count in (True, 3, 101, 8.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.n["surrounding_patches"](None, None, None, [], 0.001, count)

    def test_opening_plane_intersections_detect_crossing_surfaces(self):
        self.n["RG"].Intersect.Intersection.BrepPlane = lambda *args: (True, [Edge()], [])
        result = self.n["opening_check"](self.curves["B"], {"ring": self.ring}, 0.001)
        self.assertFalse(result["passed"])
        self.assertGreater(result["filled_samples"], 0)

    def test_reference_surfaces_cannot_bridge_disconnected_generated_patches(self):
        a = Brep(face=AnnularFace(0, 3), edge=CircleEdge(3))
        b = Brep(face=AnnularFace(0, 1), edge=CircleEdge(1))
        reference = Brep(face=AnnularFace(0, 3))
        reference.Edges = Collection([CircleEdge(3), CircleEdge(1, 1)])
        report = self.n["evaluate"]({"a": a, "b": b}, {"R1": reference}, self.curves, self.roles, self.settings)
        self.assertEqual(report["output_components"], 2)
        self.assertTrue(any(seam["passed"] for seam in report["seams"]))

    def test_matching_keeps_planar_targets_fixed_with_curved_region_limit(self):
        curved, flat = Brep(), Brep()
        curved.Faces[0].IsPlanar = lambda tolerance: False
        flat.Faces[0].IsPlanar = lambda tolerance: True
        for brep in (curved, flat):
            brep.GetBoundingBox = lambda *args: SimpleNamespace(Diagonal=SimpleNamespace(Length=10))
        report = {"passed": False, "seams": [{"first": ["flat", 0], "second": ["curved", 0], "passed": False}]}
        calls = []
        self.n["match_surfaces"] = lambda *args: calls.append(args) or {"curved": curved}
        self.n["evaluate"] = lambda *args: {"passed": True, "seams": []}
        self.n["report_score"] = lambda r: (0 if r["passed"] else 1, 0, 0)
        self.n["repair_seams"]({"flat": flat, "curved": curved}, {}, {}, {"E": "CurvedLimit"}, self.settings, report)
        self.assertEqual(calls[0][0]["brep"], "curved")
        self.assertEqual(calls[0][1]["brep"], "flat")
        self.assertFalse(calls[0][4])

    def test_multiple_openings_do_not_fall_back_to_caps(self):
        curves = {**self.curves, "B2": CircleEdge(0.5)}
        roles = {**self.roles, "B2": "Opening"}
        self.n["execute_plan"] = lambda *args: self.fail("Unsupported local layout must not create caps")
        self.assertIsNone(self.n["local_candidate"](curves, {}, roles, self.settings))

    def test_confirmation_can_cancel_before_geometry_or_ai(self):
        self.n["collect_inputs"] = lambda: (self.curves, {}, self.roles, {})
        prompts = []
        self.n["rs"] = SimpleNamespace(StringBox=lambda *args: "Build surrounding surface", GetString=lambda *args: prompts.append(args[0]) or "Cancel")
        self.n["local_candidate"] = lambda *args: self.fail("Must not construct after cancel")
        self.n["connection_settings"] = lambda: self.fail("Must not contact AI after cancel")
        self.n["agent_main"]()
        self.assertIn("relationships", prompts[0])


class FlexibleInterpretationTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.settings = {"continuity": "G1", "gap": 0.001, "angle": 0.1, "curvature": 0.001,
                         "movement_preference": 1, "movement_target": 1, "movement_hard_max": None,
                         "construction_tolerance": 1, "flexible_inputs": True, "component_limit": 1}
        self.n["print"] = lambda *args, **kwargs: None

    def test_closed_split_normalizes_retained_domain_seam(self):
        for count in (2, 3):
            with self.subTest(count=count):
                curve = SimpleNamespace(IsClosed=True, IsValid=True, Domain=Domain())
                curve.DuplicateCurve = lambda: curve
                curve.Split = lambda parameters: [curve] * count
                joined = []
                self.n["RG"].Curve = SimpleNamespace(JoinCurves=lambda parts, tolerance: joined.append(parts) or [curve])
                self.n["RG"].Brep = SimpleNamespace(CreateEdgeSurface=lambda parts: self.valid_brep())
                plan = {"operations": [{"op": "split", "id": "cut", "curve": "A", "at": [0.25, 0.75]},
                                       {"op": "edge_surface", "id": "patch", "curves": ["cut_0", "cut_1"]}]}
                output, _ = self.n["execute_plan"](plan, {"A": curve}, {}, "G1", 0.001)
                self.assertEqual(len(output), 1)
                self.assertEqual(len(joined), int(count == 3))

    def valid_brep(self):
        brep = Brep()
        brep.IsValid = True
        return brep

    def test_open_split_keeps_three_pieces(self):
        curve = SimpleNamespace(IsClosed=False, IsValid=True, Domain=Domain())
        curve.DuplicateCurve = lambda: curve
        curve.Split = lambda parameters: [curve] * 3
        seen = []
        self.n["RG"].Brep = SimpleNamespace(CreateEdgeSurface=lambda parts: seen.append(parts) or self.valid_brep())
        plan = {"operations": [{"op": "split", "id": "cut", "curve": "A", "at": [0.25, 0.75]},
                               {"op": "edge_surface", "id": "patch", "curves": ["cut_0", "cut_1", "cut_2"]}]}
        self.n["execute_plan"](plan, {"A": curve}, {}, "G1", 0.001)
        self.assertEqual(len(seen[0]), 3)

    def test_flexible_inputs_allow_free_edges_but_measure_every_curve(self):
        self.n["surface_distance"] = lambda *args: 0.75
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.001)
        report = self.n["evaluate"]({"p": Brep()}, {}, {"A": Edge()}, {"A": "Use"}, self.settings)
        self.assertTrue(report["passed"])
        self.assertEqual(report["constraints"][0]["max_distance"], 0.75)
        self.assertEqual(report["boundary_max_deviation"], 0.75)
        report = self.n["evaluate"]({"p": Brep()}, {}, {"A": Edge()}, {"A": "PreserveClosely"}, self.settings)
        self.assertFalse(report["passed"])
        self.assertEqual(report["constraints"][0]["hard_limit"], 0.5)

    def test_disconnected_flexible_output_cannot_pass(self):
        self.n["surface_distance"] = lambda *args: 0
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.001)
        report = self.n["evaluate"]({"p": Brep(), "q": Brep(edge=Edge(y=10))}, {},
                                    {"A": Edge()}, {"A": "Use"}, self.settings)
        self.assertFalse(report["passed"])
        self.assertEqual(report["output_components"], 2)

    def setup_gallery(self, answers, fail_at=None):
        added, removed, selected, transforms = [], [], [], []
        box = SimpleNamespace(Min=Point(0, 0, 0), Max=Point(10, 10, 0),
                              Diagonal=SimpleNamespace(Length=14))
        def geometry():
            obj = SimpleNamespace(GetBoundingBox=lambda _: box)
            obj.Transform = lambda transform: transforms.append(transform) or True
            obj.DuplicateCurve = geometry
            obj.DuplicateBrep = geometry
            return obj
        def add(*args):
            if fail_at is not None and len(added) == fail_at:
                return "empty"
            added.append(len(added) + 1)
            return added[-1]
        self.n["RG"].BoundingBox = lambda _: box
        self.n["RG"].Transform = SimpleNamespace(Translation=lambda *args: args)
        self.n["RG"].Point3d = Point
        self.n["RG"].TextDot = lambda *args: args
        self.n["Rhino"].DocObjects = SimpleNamespace(ObjectAttributes=lambda: SimpleNamespace())
        self.n["System"] = SimpleNamespace(Guid=SimpleNamespace(Empty="empty"))
        self.n["sc"].doc = SimpleNamespace(ModelAbsoluteTolerance=0.001,
            Objects=SimpleNamespace(AddBrep=add, AddCurve=add, AddTextDot=add,
                                    Select=lambda id: selected.append(id)),
            Views=SimpleNamespace(Redraw=lambda: None))
        answers = iter(answers)
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: next(answers),
                                        UnselectAllObjects=lambda: None, Command=lambda *args: True)
        self.n["samples"] = lambda *args: [Point(0, 0, 0), Point(10, 10, 0)]
        self.n["remove_preview"] = lambda ids: removed.extend(ids)
        self.n["report_score"] = lambda report: (report["rank"], 0)
        candidates = [("first", {"p": geometry()}, {"passed": True, "rank": 0}),
                      ("second", {"q": geometry()}, {"passed": False, "rank": 1})]
        return candidates, {"A": geometry()}, added, removed, selected, transforms

    def test_side_by_side_selection_cleans_copies_and_reviews_original(self):
        candidates, curves, added, removed, selected, transforms = self.setup_gallery(["2", "Yes", "Choose"])
        reviewed = []
        self.n["review_candidate"] = lambda output, report, ids: reviewed.append(output) or ("stop", None)
        self.assertEqual(self.n["review_alternatives"](candidates, curves, {}), ("stop", None))
        self.assertIs(reviewed[0], candidates[1][1])
        self.assertEqual(sorted(removed), added)
        self.assertEqual(len(set(transforms)), 2)
        self.assertEqual(len(added), 6)
        self.assertEqual(len(selected), 1)

    def test_gallery_refines_the_selected_option_not_the_highest_scoring_one(self):
        candidates, curves, added, removed, _, _ = self.setup_gallery(["2", "No", "RefineThisOption"])
        self.n["rs"].StringBox = lambda *args: "preserve this form and fix G1"
        decision, payload = self.n["review_alternatives"](candidates, curves, {})
        self.assertEqual(decision, "refine")
        self.assertIs(payload["candidate"], candidates[1])
        self.assertEqual(payload["feedback"], "preserve this form and fix G1")
        self.assertEqual(sorted(removed), added)

    def test_comparison_cancellation_and_add_failure_clean_previews(self):
        candidates, curves, added, removed, _, _ = self.setup_gallery(["Cancel"])
        self.assertEqual(self.n["review_alternatives"](candidates, curves, {}), ("stop", None))
        self.assertEqual(sorted(removed), added)
        candidates, curves, added, removed, _, _ = self.setup_gallery([], fail_at=1)
        with self.assertRaises(RuntimeError):
            self.n["review_alternatives"](candidates, curves, {})
        self.assertEqual(removed, added)

    def test_loft_interpretations_have_three_distinct_styles(self):
        curves = {name: SimpleNamespace(IsClosed=False) for name in ("A", "B", "C")}
        plans = self.n["interpretation_plans"](curves)
        styles = [ops[0]["style"] for _, ops in plans if ops[0]["op"] == "loft"]
        self.assertEqual(styles, ["Normal", "Loose", "Straight"])

    def test_local_interpretations_progress_fit_without_relaxing_seams(self):
        self.n["interpretation_plans"] = lambda curves: [("test", [{"op": "test"}])]
        tolerances, trials = [], []
        self.n["execute_plan"] = lambda plan, curves, refs, continuity, tolerance: (tolerances.append(tolerance) or {"p": Brep()}, {})
        def evaluate(output, refs, curves, roles, settings):
            trials.append(dict(settings))
            return {"passed": settings["movement_target"] >= 4, "failures": 0 if settings["movement_target"] >= 4 else 1}
        self.n["evaluate"] = evaluate
        self.n["repair_seams"] = lambda output, refs, curves, roles, settings, report: (output, report)
        self.n["report_score"] = lambda report: (report["failures"], 0)
        self.n["compact_inventory"] = lambda output: {"geometry": "test"}
        result = self.n["local_alternatives"]({}, {}, {}, self.settings)
        self.assertTrue(result[0][2]["passed"])
        self.assertEqual(tolerances, [1, 2, 4])
        self.assertTrue(all(trial["gap"] == 0.001 and trial["continuity"] == "G1" for trial in trials))


class SelectedRefinementTests(unittest.TestCase):
    def setUp(self):
        self.n = load_functions()
        self.n["print"] = lambda *args, **kwargs: None
        self.n["sc"].doc = SimpleNamespace(ModelUnitSystem="mm")
        self.settings = {"gap": 0.001, "continuity": "G1", "movement_target": 1,
                         "construction_tolerance": 1}
        self.current = ("chosen form", {"chosen": Brep()}, {"passed": False, "rank": 2, "seams": [{"passed": False}]})
        self.n["summary"] = lambda curve: {"points": []}
        self.n["compact_inventory"] = lambda output: {"ids": list(output)}
        self.n["report_score"] = lambda report: (report["rank"], 0)
        self.previews, self.removed, self.requests = [], [], []
        def preview(output, status):
            ids = [len(self.previews) + 1]
            self.previews.append((output, ids))
            return ids
        self.n["preview"] = preview
        self.n["remove_preview"] = lambda ids: self.removed.extend(ids)
        self.n["network_request"] = lambda action, timeout: action(timeout)
        self.execute_plan = self.n["execute_plan"]
        self.n["execute_plan"] = lambda plan, *args: ({plan["interpretation"]: Brep()}, {})
        self.n["evaluate"] = lambda *args: {"passed": False, "rank": 1, "seams": []}
        self.n["repair_seams"] = lambda output, refs, curves, roles, settings, report: (output, report)
        self.reviews = []
        self.n["review_candidate"] = lambda output, report, ids: self.reviews.append((output, ids)) or ("stop", None)

    def run_refinement(self, responses, comparisons, actions, prompts=(), limit=6):
        responses, comparisons, actions, prompts = iter(responses), iter(comparisons), iter(actions), iter(prompts)
        def request(key, model, context, timeout):
            self.requests.append(context)
            outcome = next(responses)
            if isinstance(outcome, Exception):
                raise outcome
            return {"interpretation": outcome, "operations": []}
        self.n["request_plan"] = request
        self.n["review_alternatives"] = lambda *args, **kwargs: (next(comparisons), None)
        self.n["rs"] = SimpleNamespace(GetString=lambda *args: next(actions), StringBox=lambda *args: next(prompts))
        return self.n["refine_selected"](self.current, "design", "repair G1", {"A": Edge()}, {},
                                         {"A": "Use"}, self.settings, limit, ("key", "model", 180), ["R1"])

    def test_keep_previous_then_revise_again_uses_original_selected_geometry(self):
        decision, candidate = self.run_refinement(["revision1", "revision2"], ["KeepPrevious", "UseRevision"],
                                                  ["ReviseAgain", "ReviewCurrent"], ["make it smoother"])
        self.assertEqual(decision, "stop")
        self.assertEqual(candidate[0], "revision2")
        self.assertEqual(self.requests[0]["selected_candidate"]["geometry"]["ids"], ["chosen"])
        self.assertEqual(self.requests[1]["selected_candidate"]["geometry"]["ids"], ["chosen"])
        self.assertEqual(self.requests[1]["user_revision"], "make it smoother")
        self.assertEqual(self.reviews[0][1], ["R1"])
        self.assertEqual(sorted(self.removed), list(range(1, len(self.previews) + 1)))

    def test_adopted_revision_becomes_next_revision_baseline(self):
        self.run_refinement(["revision1", "revision2"], ["UseRevision", "KeepPrevious"],
                            ["ReviseAgain", "ReviewCurrent"], ["repair remaining seams"])
        self.assertEqual(self.requests[1]["selected_candidate"]["geometry"]["ids"], ["revision1"])
        self.assertEqual(list(self.reviews[0][0]), ["revision1"])
        self.assertEqual(self.requests[1]["settings"]["continuity"], "G1")

    def test_failed_request_can_retry_without_replacing_selected_option(self):
        self.run_refinement([RuntimeError("network failed"), "revision"], ["KeepPrevious"],
                            ["Retry", "ReviewCurrent"])
        self.assertEqual(len(self.requests), 2)
        self.assertIs(self.reviews[0][0], self.current[1])
        self.assertEqual(len(self.previews), 1)

    def test_attempt_limit_can_continue_without_discarding_current(self):
        decision, candidate = self.run_refinement(["revision1", "revision2"], ["UseRevision", "UseRevision"],
                                                  ["ReviseAgain", "Continue", "BackToOptions"], ["continue"], limit=1)
        self.assertEqual(decision, "back")
        self.assertEqual(candidate[0], "revision2")
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.requests[1]["selected_candidate"]["geometry"]["ids"], ["revision1"])

    def test_request_limit_review_keeps_selected_surface(self):
        decision, candidate = self.run_refinement([RuntimeError("failed request")], [],
                                                  ["Retry", "ReviewCurrent"], limit=1)
        self.assertEqual(decision, "stop")
        self.assertIs(candidate, self.current)
        self.assertIs(self.reviews[0][0], self.current[1])
        self.assertEqual(len(self.requests), 1)

    def missing_piece_error(self):
        operation = {"op": "edge_surface", "id": "patch", "curves": ["c1_split_3", "A"]}
        try:
            self.n["validate_operation_references"](operation, {"A": Edge(), "c1_split_0": Edge(), "c1_split_1": Edge()}, {},
                                                    {"c1_split": ["c1_split_0", "c1_split_1"]}, 3)
        except ValueError as error:
            return error
        self.fail("Missing piece must be rejected")

    def test_missing_piece_explains_actual_pieces_before_construction(self):
        error = self.missing_piece_error()
        self.assertIn("produced only 2 pieces", str(error))
        self.assertEqual(error.plan_feedback["missing_reference"], "c1_split_3")
        self.assertEqual(error.plan_feedback["step"], 3)
        self.assertEqual(error.plan_feedback["split_outputs"]["c1_split"], ["c1_split_0", "c1_split_1"])
        self.n["RG"].Brep = SimpleNamespace(CreateEdgeSurface=lambda *args: self.fail("Invalid references must not reach geometry construction"))
        curve = SimpleNamespace(DuplicateCurve=lambda: Edge())
        with self.assertRaisesRegex(ValueError, "Invalid construction instructions"):
            self.execute_plan({"operations": [{"op": "edge_surface", "id": "p", "curves": ["A", "missing"]}]},
                                   {"A": curve}, {}, "G1", 0.001)

    def test_missing_surface_reference_has_available_surface_names(self):
        with self.assertRaises(ValueError) as caught:
            self.n["validate_operation_references"]({"op": "edge_curve", "id": "c", "brep": "p_3"}, {}, {"p_0": Brep()}, {}, 4)
        self.assertEqual(caught.exception.plan_feedback["available_surface_ids"], ["p_0"])
        self.assertEqual(caught.exception.plan_feedback["reference_type"], "surface")

    def test_revision_automatically_corrects_missing_piece_and_preserves_baseline(self):
        def execute(plan, *args):
            if plan["interpretation"] == "bad":
                raise self.missing_piece_error()
            return {"fixed": Brep()}, {}
        self.n["execute_plan"] = execute
        decision, candidate = self.run_refinement(["bad", "fixed"], ["KeepPrevious"], ["ReviewCurrent"])
        self.assertEqual(decision, "stop")
        self.assertIs(candidate, self.current)
        self.assertEqual(len(self.requests), 2)
        correction = self.requests[1]["feedback"][-1]
        self.assertEqual(correction["split_outputs"]["c1_split"], ["c1_split_0", "c1_split_1"])
        self.assertEqual(correction["plan"]["interpretation"], "bad")
        self.assertEqual(self.requests[1]["user_revision"], "repair G1")
        self.assertEqual(self.requests[1]["selected_candidate"]["geometry"]["ids"], ["chosen"])
        self.assertIn("report", self.requests[1]["feedback"][0])

    def test_automatic_reference_corrections_stop_after_two_retries(self):
        self.n["execute_plan"] = lambda *args: (_ for _ in ()).throw(self.missing_piece_error())
        decision, candidate = self.run_refinement(["bad1", "bad2", "bad3"], [], ["BackToOptions"])
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(decision, "back")
        self.assertIs(candidate, self.current)
        self.assertEqual(self.removed, [1])

    def test_initial_generation_sends_missing_piece_inventory_to_deepseek(self):
        self.n["collect_inputs"] = lambda: ({"A": Edge()}, {}, {"A": "Section"}, {})
        self.n["sc"].doc.ModelAbsoluteTolerance = 0.001
        answers = iter(["G1", "DeepSeekDirectly", "Yes", "Build"])
        self.n["rs"] = SimpleNamespace(StringBox=lambda *args: "keep the opening empty", GetString=lambda *args: next(answers),
                                        GetReal=lambda *args: args[1], GetInteger=lambda *args: 3)
        self.n["connection_settings"] = lambda: ("key", "model", 180)
        def request(key, model, context, timeout):
            self.requests.append(json.loads(json.dumps(context)))
            return {"operations": [{"id": "p{}".format(len(self.requests))}], "interpretation": "surround opening", "design_assessment": "test"}
        self.n["request_plan"] = request
        executions = []
        def execute(*args):
            executions.append(True)
            if len(executions) == 1:
                raise self.missing_piece_error()
            return {"p": Brep()}, {}
        self.n["execute_plan"] = execute
        self.n["review_design_session"] = lambda *args: ("stop", None)
        self.n["agent_main"]()
        self.assertEqual(len(self.requests), 3)
        self.assertEqual(self.requests[1]["brief"], "keep the opening empty")
        correction = self.requests[1]["feedback"][-1]
        self.assertEqual(correction["error_type"], "invalid_construction_reference")
        self.assertEqual(correction["missing_reference"], "c1_split_3")
        self.assertIn("c1_split_0", correction["available_curve_ids"])

    def test_failed_request_returns_current_option_to_gallery(self):
        decision, candidate = self.run_refinement([RuntimeError("bad plan")], [], ["BackToOptions"])
        self.assertEqual(decision, "back")
        self.assertIs(candidate, self.current)
        self.assertEqual(self.removed, [1])

    def test_session_updates_only_chosen_option_and_preserves_others(self):
        other = ("other", {"other": Brep()}, {"passed": False, "rank": 0})
        updated = ("updated", {"updated": Brep()}, {"passed": False, "rank": 1})
        galleries = []
        def gallery(candidates, *args):
            galleries.append(list(candidates))
            return ("refine", {"candidate": candidates[1], "feedback": "keep this shape"}) if len(galleries) == 1 else ("stop", None)
        self.n["review_alternatives"] = gallery
        self.n["refine_selected"] = lambda *args: ("back", updated)
        original = [other, self.current]
        self.n["review_design_session"](original, {}, {}, [], "design", {}, self.settings, 2, ("key", "model", 180))
        self.assertIs(galleries[1][0], other)
        self.assertIs(galleries[1][1], updated)
        self.assertIs(original[1], self.current)

    def test_direct_start_does_not_call_local_construction(self):
        self.n["collect_inputs"] = lambda: ({"A": Edge()}, {}, {"A": "Section"}, {})
        self.n["sc"].doc.ModelAbsoluteTolerance = 0.001
        self.n["local_alternatives"] = lambda *args: self.fail("Direct start must skip local construction")
        answers = iter(["G1", "DeepSeekDirectly"])
        self.n["rs"] = SimpleNamespace(StringBox=lambda *args: "design", GetString=lambda *args: next(answers),
                                        GetReal=lambda *args: args[1], GetInteger=lambda *args: 2)
        reached = []
        self.n["connection_settings"] = lambda: reached.append(True) or None
        self.n["agent_main"]()
        self.assertEqual(reached, [True])


if __name__ == "__main__":
    unittest.main()
