# Copyright (c) 2020, Frappe Technologies and contributors
# License: MIT. See LICENSE

import frappe


@frappe.whitelist()
def verto_get_coords(doctype, filters, type):
	"""Get a geojson dict representing a doctype."""
	filters = _get_map_filters(doctype, filters)

	coords = None
	if type == "location_field":
		coords = verto_return_location(doctype, filters)
	elif type == "coordinates":
		coords = verto_return_coordinates(doctype, filters)

	return verto_convert_to_geojson(type, coords)


def verto_convert_to_geojson(type, coords):
	"""Convert GPS coordinates to geoJSON string."""
	geojson = {"type": "FeatureCollection", "features": None}

	if type == "location_field":
		geojson["features"] = verto_merge_location_features_in_one(coords)
	elif type == "coordinates":
		geojson["features"] = verto_create_gps_markers(coords)

	return geojson


def verto_merge_location_features_in_one(coords):
	"""Merging all features from location field."""
	geojson_dict = []
	for element in coords:
		geojson_loc = frappe.parse_json(element["location"])
		if not geojson_loc:
			continue
		for coord in geojson_loc["features"]:
			coord["properties"]["name"] = element["name"]
			coord["properties"]["subject"] = element["subject"]			
			coord["properties"]["parent_task_name"] = element["parent_task_name"]
			coord["properties"]["project_scope_name"] = element["project_scope_name"]			
			coord["properties"]["responsible_contractor"] = element["responsible_contractor"]
			geojson_dict.append(coord.copy())

	return geojson_dict


def verto_create_gps_markers(coords):
	"""Build Marker based on latitude and longitude."""
	geojson_dict = []
	for i in coords:
		node = {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": None}}
		node["properties"]["name"] = i.name
		node["properties"]["subject"] = i.subject
		node["properties"]["parent_task_name"] = i.parent_task_name
		node["properties"]["project_scope_name"] = i.project_scope_name
		node["properties"]["responsible_contractor"] = i.responsible_contractor
		node["geometry"]["coordinates"] = [i.longitude, i.latitude]  # geojson needs it reverse!
		geojson_dict.append(node.copy())

	return geojson_dict


def verto_return_location(doctype, filters):
	"""Get name and location fields for Doctype."""
	try:
		return frappe.get_list(
			doctype,
			filters=filters,
			fields=["name", "subject", "project_scope_name", "location", "responsible_contractor", "parent_task_name"],
			limit_page_length=0,
		)
	except frappe.db.InternalError:
		frappe.msgprint(frappe._("This Doctype does not contain location fields"), raise_exception=True)


def verto_return_coordinates(doctype, filters):
	"""Get name, latitude, longitude, project_scope_name, and subject fields for Doctype."""
	try:
		return frappe.get_list(
			doctype,
			filters=filters,
			fields=["name", "subject", "project_scope_name", "latitude", "longitude", "responsible_contractor", "parent_task_name"],
			limit_page_length=0,
		)
	except frappe.db.InternalError:
		frappe.msgprint(
			frappe._("This Doctype does not contain latitude and longitude fields"), raise_exception=True
		)


def _get_map_filters(doctype, filters=None):
	"""Validate map filters; get_list applies row permissions even without filters."""
	if not frappe.has_permission(doctype, "read"):
		frappe.throw(frappe._("Not Permitted"), frappe.PermissionError)

	if isinstance(filters, str):
		filters = frappe.parse_json(filters)
	if filters is None:
		return []
	if isinstance(filters, dict):
		# Preserve the report-view shorthand previously handled by get_filters_cond.
		return {
			field: ["!=", value[1:]] if isinstance(value, str) and value.startswith("!") else value
			for field, value in filters.items()
		}
	if isinstance(filters, (list, tuple)):
		return filters
	frappe.throw(frappe._("Invalid map filters"), frappe.ValidationError)
