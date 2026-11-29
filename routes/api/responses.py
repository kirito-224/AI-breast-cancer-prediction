"""Small JSON response helpers shared by API route modules."""

from flask import jsonify


def success(data, status=200):
    response = jsonify({"success": True, "data": data})
    response.status_code = status
    response.headers["Cache-Control"] = "private, no-store"
    return response


def error(code: str, message: str, status: int):
    response = jsonify({"success": False, "error": {"code": code, "message": message}})
    response.status_code = status
    response.headers["Cache-Control"] = "private, no-store"
    return response
