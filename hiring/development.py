"""Identities reserved for the isolated local development database."""

TEACHERS = ("teacher", "teacher2", "teacher3")
SCHOOLS = ("school1", "school2", "school3")
REVIEWERS = ("reviewer", "reviewer2")
ADDRESSES = {
    name: f"{name}@example.test" for name in (*TEACHERS, *SCHOOLS, *REVIEWERS, "admin")
}
