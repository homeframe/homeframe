"""A weekly heating schedule per thermostat, run by Homeframe's own server (#398).

model.py    the household's schedules and settings, and where they are kept
plan.py     which temperature a schedule asks for at a moment, and when it next changes
service.py  the clock that sets each thermostat through Home Assistant at each change
"""
