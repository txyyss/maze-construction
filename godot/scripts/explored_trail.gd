class_name ExploredTrail
extends Node3D

const MazeInputActions = preload("res://scripts/input_actions.gd")

@export var player_path: NodePath
@export var width := 2.4
@export var thickness := 0.14
@export var surface_lift := 0.24
@export var player_gap := 2.8
@export var starts_visible := true

var _mesh_instance: MeshInstance3D
var _material := StandardMaterial3D.new()


func _ready() -> void:
	name = "ExploredTrail"
	visible = starts_visible
	_material.albedo_color = Color(0.95, 0.03, 0.02)
	_material.roughness = 0.55
	_mesh_instance = MeshInstance3D.new()
	_mesh_instance.name = "TrailMesh"
	_mesh_instance.material_override = _material
	add_child(_mesh_instance)


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed(MazeInputActions.TRAIL_TOGGLE):
		visible = not visible
		if visible:
			_refresh_mesh()
		get_viewport().set_input_as_handled()


func _process(_delta: float) -> void:
	if not visible:
		return
	_refresh_mesh()


func _refresh_mesh() -> void:
	var player := get_node_or_null(player_path)
	if player == null or not player.has_method("get_explored_trail_polyline"):
		_clear_mesh()
		return
	var polyline: Array[Vector3] = player.call("get_explored_trail_polyline")
	polyline = _trim_player_gap(polyline)
	if polyline.is_empty():
		_clear_mesh()
	else:
		_mesh_instance.mesh = _build_mesh(polyline)


func _clear_mesh() -> void:
	_mesh_instance.mesh = null


func _trim_player_gap(polyline: Array[Vector3]) -> Array[Vector3]:
	var result := polyline.duplicate()
	var remaining := player_gap
	while result.size() >= 2 and remaining > 0.0:
		var end: Vector3 = result[-1]
		var previous: Vector3 = result[-2]
		var length := previous.distance_to(end)
		if length <= remaining:
			result.pop_back()
			remaining -= length
			continue
		var t := (length - remaining) / length
		result[-1] = previous.lerp(end, t)
		remaining = 0.0
	if result.size() < 2:
		return []
	return result


func _build_mesh(polyline: Array[Vector3]) -> ArrayMesh:
	var surface := SurfaceTool.new()
	surface.begin(Mesh.PRIMITIVE_TRIANGLES)
	for point in polyline:
		_add_cap(surface, point)
	for index in range(polyline.size() - 1):
		_add_segment(surface, polyline[index], polyline[index + 1])
	return surface.commit()


func _add_segment(surface: SurfaceTool, start: Vector3, end: Vector3) -> void:
	var flat_delta := Vector3(end.x - start.x, 0.0, end.z - start.z)
	if flat_delta.length_squared() == 0.0:
		return
	var normal := Vector3(-flat_delta.z, 0.0, flat_delta.x).normalized() * (width / 2.0)
	var top_start := start.y + surface_lift
	var top_end := end.y + surface_lift
	var a_top := Vector3(start.x + normal.x, top_start, start.z + normal.z)
	var b_top := Vector3(end.x + normal.x, top_end, end.z + normal.z)
	var c_top := Vector3(end.x - normal.x, top_end, end.z - normal.z)
	var d_top := Vector3(start.x - normal.x, top_start, start.z - normal.z)
	var a_bottom := a_top - Vector3.UP * thickness
	var b_bottom := b_top - Vector3.UP * thickness
	var c_bottom := c_top - Vector3.UP * thickness
	var d_bottom := d_top - Vector3.UP * thickness
	_add_prism(surface, a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _add_cap(surface: SurfaceTool, point: Vector3) -> void:
	var half_width := width / 2.0
	var top := point.y + surface_lift
	var a_top := Vector3(point.x - half_width, top, point.z - half_width)
	var b_top := Vector3(point.x + half_width, top, point.z - half_width)
	var c_top := Vector3(point.x + half_width, top, point.z + half_width)
	var d_top := Vector3(point.x - half_width, top, point.z + half_width)
	var a_bottom := a_top - Vector3.UP * thickness
	var b_bottom := b_top - Vector3.UP * thickness
	var c_bottom := c_top - Vector3.UP * thickness
	var d_bottom := d_top - Vector3.UP * thickness
	_add_prism(surface, a_top, b_top, c_top, d_top, a_bottom, b_bottom, c_bottom, d_bottom)


func _add_prism(
	surface: SurfaceTool,
	a_top: Vector3,
	b_top: Vector3,
	c_top: Vector3,
	d_top: Vector3,
	a_bottom: Vector3,
	b_bottom: Vector3,
	c_bottom: Vector3,
	d_bottom: Vector3
) -> void:
	_add_triangle(surface, a_top, b_top, c_top)
	_add_triangle(surface, a_top, c_top, d_top)
	_add_triangle(surface, a_bottom, c_bottom, b_bottom)
	_add_triangle(surface, a_bottom, d_bottom, c_bottom)
	_add_triangle(surface, a_top, a_bottom, b_bottom)
	_add_triangle(surface, a_top, b_bottom, b_top)
	_add_triangle(surface, b_top, b_bottom, c_bottom)
	_add_triangle(surface, b_top, c_bottom, c_top)
	_add_triangle(surface, c_top, c_bottom, d_bottom)
	_add_triangle(surface, c_top, d_bottom, d_top)
	_add_triangle(surface, d_top, d_bottom, a_bottom)
	_add_triangle(surface, d_top, a_bottom, a_top)


func _add_triangle(surface: SurfaceTool, a: Vector3, b: Vector3, c: Vector3) -> void:
	var normal := (b - a).cross(c - a).normalized()
	for point in [a, b, c]:
		surface.set_normal(normal)
		surface.add_vertex(point)
