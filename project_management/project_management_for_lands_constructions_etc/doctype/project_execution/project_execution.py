# Copyright (c) 2026, Prajwal k and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, nowdate

from project_management.status import (
	COMPLETED,
	IN_PROGRESS,
	OPEN,
	PROJECT_STATUSES,
)


class ProjectExecution(Document):
	def validate(self):
		if not self.start_date:
			self.start_date = nowdate()

	def after_insert(self):
		self.create_task_instances()
		self.update_progress()

	def create_task_instances(self):
		"""Spec 7: a live project owns independent task instances copied from the template."""
		template = frappe.get_doc("Project Master Template", self.project_master)
		if template.docstatus != 1:
			frappe.throw(_("Project Master Template {0} must be submitted").format(self.project_master))

		for row in template.task_details:
			instance = frappe.new_doc("Project Task Instance")
			instance.project_execution = self.name
			instance.task = row.task
			instance.task_name = row.task_name or frappe.db.get_value("Task Master", row.task, "task_master")
			instance.sequence = row.idx
			instance.concern_person = row.concern_person
			instance.current_status = OPEN
			instance.activation_date = self.start_date
			instance.completion_timeline_in_days = row.completion_timeline_in_days
			instance.enable_reminders = row.enable_reminders
			instance.reminder_in_days = row.reminder_in_days
			instance.insert(ignore_permissions=True)

	def update_progress(self, status=None):
		"""Refresh the task counters. The project's own status is never derived here.

		Task progress and project status are independent: closing a task says nothing
		about whether the project is On Hold, Cancelled or finished. The status moves
		only when somebody sets it — on this project, or through the Project Status
		field of a Project Tracker entry, which passes it in as `status`.
		"""
		rows = frappe.get_all(
			"Project Task Instance",
			filters={"project_execution": self.name},
			fields=["current_status", "due_date"],
		)

		total = len(rows)
		completed = len([r for r in rows if r.current_status == COMPLETED])
		in_progress = len([r for r in rows if r.current_status == IN_PROGRESS])
		open_tasks = total - completed - in_progress
		due_dates = [r.due_date for r in rows if r.due_date]

		values = {
			"total_tasks": total,
			"completed_tasks": completed,
			"in_progress_tasks": in_progress,
			"open_tasks": open_tasks,
			"progress_percent": flt(completed * 100.0 / total, 2) if total else 0,
			"expected_end_date": max(due_dates) if due_dates else None,
		}

		if status:
			if status not in PROJECT_STATUSES:
				frappe.throw(_("{0} is not a valid Project Status").format(frappe.bold(status)))
			values["status"] = status

		self.db_set(values, update_modified=False)

	@frappe.whitelist()
	def get_pipeline(self):
		from project_management.api import get_project_pipeline

		return get_project_pipeline(self.name)
