# Copyright (c) 2026, Prajwal k and Contributors
# See license.txt

import frappe
from frappe.tests import IntegrationTestCase

from project_management.status import CANCELLED, COMPLETED, IN_PROGRESS, ON_HOLD, OPEN

EXTRA_TEST_RECORD_DEPENDENCIES = []
IGNORE_TEST_RECORD_DEPENDENCIES = []


class IntegrationTestProjectTracker(IntegrationTestCase):
	"""A tracker entry's Status belongs to the selected task; the project moves only
	when somebody edits Project Status on the entry."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()

		cls.employee = frappe.get_all("Employee", filters={"status": "Active"}, pluck="name")[0]
		work = make_type_of_work("_Test Status Isolation Work")
		cls.tasks = [make_task_master(f"_Test Status Task {i}") for i in (1, 2)]
		cls.template = make_template("_Test Status Isolation Template", work, cls.tasks, cls.employee)

	def make_tracker(self, **kwargs):
		"""One tracker owns one live project, so each test gets its own project name."""
		values = {
			"doctype": "Project Tracker",
			"project_template": self.template,
			"project_name": f"_Test Status Project {frappe.generate_hash(length=8)}",
			"task": self.tasks[0],
			"remarks": "first update",
		}
		values.update(kwargs)
		return frappe.get_doc(values).insert(ignore_permissions=True)

	def project_status(self, tracker):
		return frappe.db.get_value("Project Execution", tracker.project, "status")

	def task_status(self, tracker):
		return frappe.db.get_value("Project Task Instance", tracker.task_instance, "current_status")

	def test_task_status_does_not_move_the_project(self):
		tracker = self.make_tracker()
		self.assertEqual(self.task_status(tracker), IN_PROGRESS)
		self.assertEqual(self.project_status(tracker), OPEN)

		tracker.status = COMPLETED
		tracker.remarks = "task finished"
		tracker.save(ignore_permissions=True)

		self.assertEqual(self.task_status(tracker), COMPLETED)
		self.assertEqual(self.project_status(tracker), OPEN)

	def test_every_task_completed_still_leaves_the_project_alone(self):
		tracker = self.make_tracker(status=COMPLETED)

		for task in self.tasks[1:]:
			tracker.task = task
			tracker.status = COMPLETED
			tracker.remarks = f"closing {task}"
			tracker.save(ignore_permissions=True)

		statuses = frappe.get_all(
			"Project Task Instance",
			filters={"project_execution": tracker.project},
			pluck="current_status",
		)
		self.assertEqual(set(statuses), {COMPLETED})
		self.assertEqual(self.project_status(tracker), OPEN)

	def test_project_status_moves_the_project_and_not_the_task(self):
		tracker = self.make_tracker()

		tracker.project_status = ON_HOLD
		tracker.remarks = "project paused"
		tracker.save(ignore_permissions=True)

		self.assertEqual(self.project_status(tracker), ON_HOLD)
		self.assertEqual(self.task_status(tracker), IN_PROGRESS)

	def test_unchanged_project_status_never_overwrites_the_project(self):
		tracker = self.make_tracker(project_status=ON_HOLD)
		self.assertEqual(self.project_status(tracker), ON_HOLD)

		# Somebody moves the project itself; the entry still carries the old On Hold.
		frappe.db.set_value("Project Execution", tracker.project, "status", CANCELLED)

		tracker.status = COMPLETED
		tracker.remarks = "another task update"
		tracker.save(ignore_permissions=True)

		self.assertEqual(self.project_status(tracker), CANCELLED)
		self.assertEqual(self.task_status(tracker), COMPLETED)

	def test_counters_still_track_the_tasks(self):
		tracker = self.make_tracker(status=COMPLETED)

		counters = frappe.db.get_value(
			"Project Execution",
			tracker.project,
			["total_tasks", "completed_tasks", "in_progress_tasks", "open_tasks", "progress_percent"],
			as_dict=True,
		)
		self.assertEqual(counters.total_tasks, 2)
		self.assertEqual(counters.completed_tasks, 1)
		self.assertEqual(counters.open_tasks, 1)
		self.assertEqual(counters.progress_percent, 50)

	def test_invalid_project_status_is_rejected(self):
		tracker = self.make_tracker()
		project = frappe.get_doc("Project Execution", tracker.project)

		self.assertRaises(frappe.ValidationError, project.update_progress, status="Nonsense")


def make_type_of_work(work_name):
	existing = frappe.db.get_value("Type of Work Masters", {"work_name": work_name})
	if existing:
		return existing

	return frappe.get_doc({"doctype": "Type of Work Masters", "work_name": work_name}).insert(
		ignore_permissions=True
	).name


def make_task_master(task_name):
	existing = frappe.db.get_value("Task Master", {"task_master": task_name})
	if existing:
		return existing

	return frappe.get_doc({"doctype": "Task Master", "task_master": task_name}).insert(
		ignore_permissions=True
	).name


def make_template(project_name, type_of_work, tasks, employee):
	"""A submitted template, which is what a tracker entry is allowed to build from."""
	if frappe.db.exists("Project Master Template", project_name):
		return project_name

	template = frappe.get_doc(
		{
			"doctype": "Project Master Template",
			"project_name": project_name,
			"type_of_work": type_of_work,
			"task_details": [
				{
					"task": task,
					"concern_person": employee,
					"completion_timeline_in_days": 5,
					"enable_reminders": 0,
				}
				for task in tasks
			],
		}
	).insert(ignore_permissions=True)
	template.submit()
	return template.name
