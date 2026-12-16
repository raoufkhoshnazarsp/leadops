import json

import frappe
from frappe import _
from frappe.query_builder import Case, DocType
from frappe.query_builder.functions import Avg, Coalesce, Count, Date, DateFormat, IfNull, Sum
from pypika.functions import Function

from crm.fcrm.doctype.crm_dashboard.crm_dashboard import create_default_manager_dashboard
from crm.utils import sales_user_only


# Custom function for TIMESTAMPDIFF (MySQL/MariaDB)
class TimestampDiff(Function):
	def __init__(self, unit, start, end, **kwargs):
		super().__init__("TIMESTAMPDIFF", unit, start, end, **kwargs)


@frappe.whitelist()
def reset_to_default():
	frappe.only_for("System Manager", True)
	create_default_manager_dashboard(force=True)


@frappe.whitelist()
@sales_user_only
def get_dashboard(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get the dashboard data for the CRM dashboard.
	"""

	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	roles = frappe.get_roles(frappe.session.user)
	is_sales_manager = "Sales Manager" in roles or "System Manager" in roles
	is_sales_user = "Sales User" in roles and not is_sales_manager

	if is_sales_user:
		user = frappe.session.user

	# Specialists need a daily workspace, not manager-only queues such as
	# "waiting for review" and "ready for assignment". Reuse the same audited
	# metrics with a compact layout scoped to the logged-in specialist.
	specialist_layout = [
		{"name": "active_sales_leads", "type": "number_chart", "layout": {"x": 0, "y": 0, "w": 5, "h": 3, "i": "active_sales_leads"}},
		{"name": "untouched_assigned", "type": "number_chart", "layout": {"x": 5, "y": 0, "w": 5, "h": 3, "i": "untouched_assigned"}},
		{"name": "overdue_followups", "type": "number_chart", "layout": {"x": 10, "y": 0, "w": 5, "h": 3, "i": "overdue_followups"}},
		{"name": "contract_pipeline", "type": "number_chart", "layout": {"x": 15, "y": 0, "w": 5, "h": 3, "i": "contract_pipeline"}},
		{"name": "acquisition_funnel", "type": "funnel_chart", "layout": {"x": 0, "y": 3, "w": 20, "h": 13, "i": "acquisition_funnel"}},
		{"name": "pipeline_outcomes", "type": "axis_chart", "layout": {"x": 0, "y": 16, "w": 20, "h": 9, "i": "pipeline_outcomes"}},
		{"name": "negotiation_results", "type": "donut_chart", "layout": {"x": 0, "y": 25, "w": 8, "h": 10, "i": "negotiation_results"}},
		{"name": "stage_aging", "type": "axis_chart", "layout": {"x": 8, "y": 25, "w": 12, "h": 10, "i": "stage_aging"}},
	]

	dashboard = frappe.db.exists("CRM Dashboard", "Manager Dashboard")

	layout = specialist_layout if is_sales_user else []

	if is_sales_user:
		pass
	elif not dashboard:
		layout = json.loads(create_default_manager_dashboard())
		frappe.db.commit()
	else:
		layout = json.loads(frappe.db.get_value("CRM Dashboard", "Manager Dashboard", "layout") or "[]")

	for l in layout:
		method_name = f"get_{l['name']}"
		if hasattr(frappe.get_attr("crm.api.dashboard"), method_name):
			method = getattr(frappe.get_attr("crm.api.dashboard"), method_name)
			l["data"] = method(from_date, to_date, user)
		else:
			l["data"] = None

	return layout


@frappe.whitelist()
@sales_user_only
def get_chart(
	name: str, type: str, from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get number chart data for the dashboard.
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	roles = frappe.get_roles(frappe.session.user)
	is_sales_manager = "Sales Manager" in roles or "System Manager" in roles
	is_sales_user = "Sales User" in roles and not is_sales_manager

	if is_sales_user:
		user = frappe.session.user

	method_name = f"get_{name}"
	if hasattr(frappe.get_attr("crm.api.dashboard"), method_name):
		method = getattr(frappe.get_attr("crm.api.dashboard"), method_name)
		return method(from_date, to_date, user)
	else:
		return {"error": _("Invalid chart name")}


def get_total_leads(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get lead count for the dashboard.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Lead = DocType("CRM Lead")

	# Build conditions for current period
	current_cond = (Lead.creation >= from_date) & (Lead.creation < to_date_plus_one)
	if user:
		current_cond = current_cond & (Lead.lead_owner == user)

	# Build conditions for previous period
	prev_cond = (Lead.creation >= prev_from_date) & (Lead.creation < from_date)
	if user:
		prev_cond = prev_cond & (Lead.lead_owner == user)

	# Build query with CASE expressions
	query = frappe.qb.from_(Lead).select(
		Count(Case().when(current_cond, Lead.name).else_(None)).as_("current_month_leads"),
		Count(Case().when(prev_cond, Lead.name).else_(None)).as_("prev_month_leads"),
	)

	result = query.run(as_dict=True)

	current_month_leads = result[0].current_month_leads or 0
	prev_month_leads = result[0].prev_month_leads or 0

	delta_in_percentage = (
		(current_month_leads - prev_month_leads) / prev_month_leads * 100 if prev_month_leads else 0
	)

	return {
		"title": _("Total leads"),
		"tooltip": _("Total number of leads"),
		"value": current_month_leads,
		"delta": delta_in_percentage,
		"deltaSuffix": "%",
	}


def get_ongoing_deals(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get ongoing deal count for the dashboard, and also calculate average deal value for ongoing deals.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build conditions for current period
	current_cond = (
		(Deal.creation >= from_date)
		& (Deal.creation < to_date_plus_one)
		& (Status.type.notin(["Won", "Lost"]))
	)
	if user:
		current_cond = current_cond & (Deal.deal_owner == user)

	# Build conditions for previous period
	prev_cond = (
		(Deal.creation >= prev_from_date) & (Deal.creation < from_date) & (Status.type.notin(["Won", "Lost"]))
	)
	if user:
		prev_cond = prev_cond & (Deal.deal_owner == user)

	# Build query with CASE expressions
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Count(Case().when(current_cond, Deal.name).else_(None)).as_("current_month_deals"),
			Count(Case().when(prev_cond, Deal.name).else_(None)).as_("prev_month_deals"),
		)
	)

	result = query.run(as_dict=True)

	current_month_deals = result[0].current_month_deals or 0
	prev_month_deals = result[0].prev_month_deals or 0

	delta_in_percentage = (
		(current_month_deals - prev_month_deals) / prev_month_deals * 100 if prev_month_deals else 0
	)

	return {
		"title": _("Ongoing deals"),
		"tooltip": _("Total number of non won/lost deals"),
		"value": current_month_deals,
		"delta": delta_in_percentage,
		"deltaSuffix": "%",
	}


def get_average_ongoing_deal_value(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get ongoing deal count for the dashboard, and also calculate average deal value for ongoing deals.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build conditions for current period
	current_cond = (
		(Deal.creation >= from_date)
		& (Deal.creation < to_date_plus_one)
		& (Status.type.notin(["Won", "Lost"]))
	)
	if user:
		current_cond = current_cond & (Deal.deal_owner == user)

	# Build conditions for previous period
	prev_cond = (
		(Deal.creation >= prev_from_date) & (Deal.creation < from_date) & (Status.type.notin(["Won", "Lost"]))
	)
	if user:
		prev_cond = prev_cond & (Deal.deal_owner == user)

	# Calculate deal value with exchange rate
	deal_value_expr = Deal.deal_value * IfNull(Deal.exchange_rate, 1)

	# Build query with CASE expressions
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Avg(Case().when(current_cond, deal_value_expr).else_(None)).as_("current_month_avg_value"),
			Avg(Case().when(prev_cond, deal_value_expr).else_(None)).as_("prev_month_avg_value"),
		)
	)

	result = query.run(as_dict=True)

	current_month_avg_value = result[0].current_month_avg_value or 0
	prev_month_avg_value = result[0].prev_month_avg_value or 0

	avg_value_delta = current_month_avg_value - prev_month_avg_value if prev_month_avg_value else 0

	return {
		"title": _("Avg. ongoing deal value"),
		"tooltip": _("Average deal value of non won/lost deals"),
		"value": current_month_avg_value,
		"delta": avg_value_delta,
		"prefix": get_base_currency_symbol(),
	}


def get_won_deals(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get won deal count for the dashboard, and also calculate average deal value for won deals.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build conditions for current period
	current_cond = (
		(Deal.closed_date >= from_date) & (Deal.closed_date < to_date_plus_one) & (Status.type == "Won")
	)
	if user:
		current_cond = current_cond & (Deal.deal_owner == user)

	# Build conditions for previous period
	prev_cond = (Deal.closed_date >= prev_from_date) & (Deal.closed_date < from_date) & (Status.type == "Won")
	if user:
		prev_cond = prev_cond & (Deal.deal_owner == user)

	# Build query with CASE expressions
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Count(Case().when(current_cond, Deal.name).else_(None)).as_("current_month_deals"),
			Count(Case().when(prev_cond, Deal.name).else_(None)).as_("prev_month_deals"),
		)
	)

	result = query.run(as_dict=True)

	current_month_deals = result[0].current_month_deals or 0
	prev_month_deals = result[0].prev_month_deals or 0

	delta_in_percentage = (
		(current_month_deals - prev_month_deals) / prev_month_deals * 100 if prev_month_deals else 0
	)

	return {
		"title": _("Won deals"),
		"tooltip": _("Total number of won deals based on its closure date"),
		"value": current_month_deals,
		"delta": delta_in_percentage,
		"deltaSuffix": "%",
	}


def get_average_won_deal_value(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get won deal count for the dashboard, and also calculate average deal value for won deals.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build conditions for current period
	current_cond = (
		(Deal.closed_date >= from_date) & (Deal.closed_date < to_date_plus_one) & (Status.type == "Won")
	)
	if user:
		current_cond = current_cond & (Deal.deal_owner == user)

	# Build conditions for previous period
	prev_cond = (Deal.closed_date >= prev_from_date) & (Deal.closed_date < from_date) & (Status.type == "Won")
	if user:
		prev_cond = prev_cond & (Deal.deal_owner == user)

	# Calculate deal value with exchange rate
	deal_value_expr = Deal.deal_value * IfNull(Deal.exchange_rate, 1)

	# Build query with CASE expressions
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Avg(Case().when(current_cond, deal_value_expr).else_(None)).as_("current_month_avg_value"),
			Avg(Case().when(prev_cond, deal_value_expr).else_(None)).as_("prev_month_avg_value"),
		)
	)

	result = query.run(as_dict=True)

	current_month_avg_value = result[0].current_month_avg_value or 0
	prev_month_avg_value = result[0].prev_month_avg_value or 0

	avg_value_delta = current_month_avg_value - prev_month_avg_value if prev_month_avg_value else 0

	return {
		"title": _("Avg. won deal value"),
		"tooltip": _("Average deal value of won deals"),
		"value": current_month_avg_value,
		"delta": avg_value_delta,
		"prefix": get_base_currency_symbol(),
	}


def get_average_deal_value(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get average deal value for the dashboard.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build conditions for current period
	current_cond = (Deal.creation >= from_date) & (Deal.creation < to_date_plus_one) & (Status.type != "Lost")
	if user:
		current_cond = current_cond & (Deal.deal_owner == user)

	# Build conditions for previous period
	prev_cond = (Deal.creation >= prev_from_date) & (Deal.creation < from_date) & (Status.type != "Lost")
	if user:
		prev_cond = prev_cond & (Deal.deal_owner == user)

	# Calculate deal value with exchange rate
	deal_value_expr = Deal.deal_value * IfNull(Deal.exchange_rate, 1)

	# Build query with CASE expressions
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Avg(Case().when(current_cond, deal_value_expr).else_(None)).as_("current_month_avg"),
			Avg(Case().when(prev_cond, deal_value_expr).else_(None)).as_("prev_month_avg"),
		)
	)

	result = query.run(as_dict=True)

	current_month_avg = result[0].current_month_avg or 0
	prev_month_avg = result[0].prev_month_avg or 0

	delta = current_month_avg - prev_month_avg if prev_month_avg else 0

	return {
		"title": _("Avg. deal value"),
		"tooltip": _("Average deal value of ongoing & won deals"),
		"value": current_month_avg,
		"prefix": get_base_currency_symbol(),
		"delta": delta,
		"deltaSuffix": "%",
	}


def get_average_time_to_close_a_lead(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get average time to close deals for the dashboard.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)
	prev_to_date = from_date

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")
	Lead = DocType("CRM Lead")

	# Base condition: closed_date is not null and status type is Won
	base_cond = (Deal.closed_date.isnotnull()) & (Status.type == "Won")
	if user:
		base_cond = base_cond & (Deal.deal_owner == user)

	# Current period condition
	current_cond = (Deal.closed_date >= from_date) & (Deal.closed_date < to_date_plus_one)

	# Previous period condition
	prev_cond = (Deal.closed_date >= prev_from_date) & (Deal.closed_date < prev_to_date)

	# Calculate time difference from lead/deal creation to deal closure
	time_diff = TimestampDiff(
		frappe.qb.terms.LiteralValue("DAY"), Coalesce(Lead.creation, Deal.creation), Deal.closed_date
	)

	# Build query
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.left_join(Lead)
		.on(Deal.lead == Lead.name)
		.where(base_cond)
		.select(
			Avg(Case().when(current_cond, time_diff).else_(None)).as_("current_avg_lead"),
			Avg(Case().when(prev_cond, time_diff).else_(None)).as_("prev_avg_lead"),
		)
	)

	result = query.run(as_dict=True)

	current_avg_lead = result[0].current_avg_lead or 0
	prev_avg_lead = result[0].prev_avg_lead or 0
	delta_lead = current_avg_lead - prev_avg_lead if prev_avg_lead else 0

	return {
		"title": _("Avg. time to close a lead"),
		"tooltip": _("Average time taken from lead creation to deal closure"),
		"value": current_avg_lead,
		"suffix": " days",
		"delta": delta_lead,
		"deltaSuffix": " days",
		"negativeIsBetter": True,
	}


def get_average_time_to_close_a_deal(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get average time to close deals for the dashboard.
	"""
	diff = frappe.utils.date_diff(to_date, from_date)
	if diff == 0:
		diff = 1

	prev_from_date = frappe.utils.add_days(from_date, -diff)
	to_date_plus_one = frappe.utils.add_days(to_date, 1)
	prev_to_date = from_date

	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")
	Lead = DocType("CRM Lead")

	# Base condition: closed_date is not null and status type is Won
	base_cond = (Deal.closed_date.isnotnull()) & (Status.type == "Won")
	if user:
		base_cond = base_cond & (Deal.deal_owner == user)

	# Current period condition
	current_cond = (Deal.closed_date >= from_date) & (Deal.closed_date < to_date_plus_one)

	# Previous period condition
	prev_cond = (Deal.closed_date >= prev_from_date) & (Deal.closed_date < prev_to_date)

	# Calculate time difference from deal creation to deal closure
	time_diff = TimestampDiff(frappe.qb.terms.LiteralValue("DAY"), Deal.creation, Deal.closed_date)

	# Build query
	query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.left_join(Lead)
		.on(Deal.lead == Lead.name)
		.where(base_cond)
		.select(
			Avg(Case().when(current_cond, time_diff).else_(None)).as_("current_avg_deal"),
			Avg(Case().when(prev_cond, time_diff).else_(None)).as_("prev_avg_deal"),
		)
	)

	result = query.run(as_dict=True)

	current_avg_deal = result[0].current_avg_deal or 0
	prev_avg_deal = result[0].prev_avg_deal or 0
	delta_deal = current_avg_deal - prev_avg_deal if prev_avg_deal else 0

	return {
		"title": _("Avg. time to close a deal"),
		"tooltip": _("Average time taken from deal creation to deal closure"),
		"value": current_avg_deal,
		"suffix": " days",
		"delta": delta_deal,
		"deltaSuffix": " days",
		"negativeIsBetter": True,
	}


def get_sales_trend(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get sales trend data for the dashboard.
	[
		{ date: new Date('2024-05-01'), leads: 45, deals: 23, won_deals: 12 },
		{ date: new Date('2024-05-02'), leads: 50, deals: 30, won_deals: 15 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	Lead = DocType("CRM Lead")
	Deal = DocType("CRM Deal")
	Status = DocType("CRM Deal Status")

	# Build leads query
	leads_query = (
		frappe.qb.from_(Lead)
		.select(
			Date(Lead.creation).as_("date"),
			Count("*").as_("leads"),
			frappe.qb.terms.ValueWrapper(0).as_("deals"),
			frappe.qb.terms.ValueWrapper(0).as_("won_deals"),
		)
		.where(Date(Lead.creation).between(from_date, to_date))
	)

	if user:
		leads_query = leads_query.where(Lead.lead_owner == user)

	leads_query = leads_query.groupby(Date(Lead.creation))

	# Build deals query
	deals_query = (
		frappe.qb.from_(Deal)
		.join(Status)
		.on(Deal.status == Status.name)
		.select(
			Date(Deal.creation).as_("date"),
			frappe.qb.terms.ValueWrapper(0).as_("leads"),
			Count("*").as_("deals"),
			Sum(Case().when(Status.type == "Won", 1).else_(0)).as_("won_deals"),
		)
		.where(Date(Deal.creation).between(from_date, to_date))
	)

	if user:
		deals_query = deals_query.where(Deal.deal_owner == user)

	deals_query = deals_query.groupby(Date(Deal.creation))

	# Combine with UNION ALL and aggregate by date
	union_query = leads_query.union_all(deals_query)

	# Wrap in outer query to aggregate by date
	daily = (
		frappe.qb.from_(union_query)
		.select(
			DateFormat(union_query.date, "%Y-%m-%d").as_("date"),
			Sum(union_query.leads).as_("leads"),
			Sum(union_query.deals).as_("deals"),
			Sum(union_query.won_deals).as_("won_deals"),
		)
		.groupby(union_query.date)
		.orderby(union_query.date)
	)

	result = daily.run(as_dict=True)

	sales_trend = [
		{
			"date": frappe.utils.get_datetime(row.date).strftime("%Y-%m-%d"),
			"leads": row.leads or 0,
			"deals": row.deals or 0,
			"won_deals": row.won_deals or 0,
		}
		for row in result
	]

	return {
		"data": sales_trend,
		"title": _("Sales trend"),
		"subtitle": _("Daily performance of leads, deals, and wins"),
		"xAxis": {
			"title": _("Date"),
			"key": "date",
			"type": "time",
			"timeGrain": "day",
		},
		"yAxis": {
			"title": _("Count"),
		},
		"series": [
			{"name": "leads", "type": "line", "showDataPoints": True},
			{"name": "deals", "type": "line", "showDataPoints": True},
			{"name": "won_deals", "type": "line", "showDataPoints": True},
		],
	}


def get_forecasted_revenue(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get forecasted revenue for the dashboard.
	[
		{ date: new Date('2024-05-01'), forecasted: 1200000, actual: 980000 },
		{ date: new Date('2024-06-01'), forecasted: 1350000, actual: 1120000 },
		{ date: new Date('2024-07-01'), forecasted: 1600000, actual: "" },
		{ date: new Date('2024-08-01'), forecasted: 1500000, actual: "" },
		...
	]
	"""
	# Using Frappe Query Builder with CASE expressions
	CRMDeal = DocType("CRM Deal")
	CRMDealStatus = DocType("CRM Deal Status")

	# Calculate the date 12 months ago
	twelve_months_ago = frappe.utils.add_months(frappe.utils.nowdate(), -12)

	forecasted_value = (
		Case()
		.when(CRMDealStatus.type == "Lost", CRMDeal.expected_deal_value * IfNull(CRMDeal.exchange_rate, 1))
		.else_(
			CRMDeal.expected_deal_value
			* IfNull(CRMDeal.probability, 0)
			/ 100
			* IfNull(CRMDeal.exchange_rate, 1)
		)
	)

	actual_value = (
		Case()
		.when(CRMDealStatus.type == "Won", CRMDeal.deal_value * IfNull(CRMDeal.exchange_rate, 1))
		.else_(0)
	)

	query = (
		frappe.qb.from_(CRMDeal)
		.join(CRMDealStatus)
		.on(CRMDeal.status == CRMDealStatus.name)
		.select(
			DateFormat(CRMDeal.expected_closure_date, "%Y-%m").as_("month"),
			Sum(forecasted_value).as_("forecasted"),
			Sum(actual_value).as_("actual"),
		)
		.where(CRMDeal.expected_closure_date >= twelve_months_ago)
		.groupby(DateFormat(CRMDeal.expected_closure_date, "%Y-%m"))
		.orderby(DateFormat(CRMDeal.expected_closure_date, "%Y-%m"))
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	for row in result:
		row["month"] = frappe.utils.get_datetime(row["month"]).strftime("%Y-%m-01")
		row["forecasted"] = row["forecasted"] or ""
		row["actual"] = row["actual"] or ""

	return {
		"data": result or [],
		"title": _("Forecasted revenue"),
		"subtitle": _("Projected vs actual revenue based on deal probability"),
		"xAxis": {
			"title": _("Month"),
			"key": "month",
			"type": "time",
			"timeGrain": "month",
		},
		"yAxis": {
			"title": _("Revenue") + f" ({get_base_currency_symbol()})",
		},
		"series": [
			{"name": "forecasted", "type": "line", "showDataPoints": True},
			{"name": "actual", "type": "line", "showDataPoints": True},
		],
	}


def get_funnel_conversion(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get funnel conversion data for the dashboard.
	[
		{ stage: 'Leads', count: 120 },
		{ stage: 'Qualification', count: 100 },
		{ stage: 'Negotiation', count: 80 },
		{ stage: 'Ready to Close', count: 60 },
		{ stage: 'Won', count: 30 },
		...
	]
	"""
	lead_conds = ""
	deal_conds = ""

	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	lead_filters = {"from": from_date, "to": to_date}
	deal_filters = {"from": from_date, "to": to_date}

	if user:
		lead_conds += " AND lead_owner = %(user)s"
		deal_conds += " AND deal_owner = %(user)s"
		lead_filters["user"] = user
		deal_filters["user"] = user

	result = []

	# Get total leads using Query Builder
	CRMLead = DocType("CRM Lead")

	query = (
		frappe.qb.from_(CRMLead)
		.select(Count("*").as_("count"))
		.where(Date(CRMLead.creation).between(from_date, to_date))
	)

	if user:
		query = query.where(CRMLead.lead_owner == user)

	total_leads = query.run(as_dict=True)
	total_leads_count = total_leads[0].count if total_leads else 0

	result.append({"stage": "Leads", "count": total_leads_count})

	result += get_deal_status_change_counts(from_date, to_date, deal_conds, deal_filters)

	return {
		"data": result or [],
		"title": _("Funnel conversion"),
		"subtitle": _("Lead to deal conversion pipeline"),
		"xAxis": {
			"title": _("Stage"),
			"key": "stage",
			"type": "category",
		},
		"yAxis": {
			"title": _("Count"),
		},
		"swapXY": True,
		"series": [
			{
				"name": "count",
				"type": "bar",
				"echartOptions": {
					"colorBy": "data",
				},
			},
		],
	}


def get_deals_by_stage_axis(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get deal data by stage for the dashboard.
	[
		{ stage: 'Prospecting', count: 120 },
		{ stage: 'Negotiation', count: 45 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder with NOT IN clause
	CRMDeal = DocType("CRM Deal")
	CRMDealStatus = DocType("CRM Deal Status")

	query = (
		frappe.qb.from_(CRMDeal)
		.join(CRMDealStatus)
		.on(CRMDeal.status == CRMDealStatus.name)
		.select(CRMDeal.status.as_("stage"), Count("*").as_("count"), CRMDealStatus.type.as_("status_type"))
		.where((Date(CRMDeal.creation).between(from_date, to_date)) & (CRMDealStatus.type.notin(["Lost"])))
		.groupby(CRMDeal.status)
		.orderby(Count("*"), order=frappe.qb.desc)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Deals by ongoing & won stage"),
		"xAxis": {
			"title": _("Stage"),
			"key": "stage",
			"type": "category",
		},
		"yAxis": {"title": _("Count")},
		"series": [
			{"name": "count", "type": "bar"},
		],
	}


def get_deals_by_stage_donut(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get deal data by stage for the dashboard.
	[
		{ stage: 'Prospecting', count: 120 },
		{ stage: 'Negotiation', count: 45 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder with JOIN
	CRMDeal = DocType("CRM Deal")
	CRMDealStatus = DocType("CRM Deal Status")

	query = (
		frappe.qb.from_(CRMDeal)
		.join(CRMDealStatus)
		.on(CRMDeal.status == CRMDealStatus.name)
		.select(CRMDeal.status.as_("stage"), Count("*").as_("count"), CRMDealStatus.type.as_("status_type"))
		.where(Date(CRMDeal.creation).between(from_date, to_date))
		.groupby(CRMDeal.status)
		.orderby(Count("*"), order=frappe.qb.desc)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Deals by stage"),
		"subtitle": _("Current pipeline distribution"),
		"categoryColumn": "stage",
		"valueColumn": "count",
	}


def get_lost_deal_reasons(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get lost deal reasons for the dashboard.
	[
		{ reason: 'Price too high', count: 20 },
		{ reason: 'Competitor won', count: 15 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder with JOIN
	CRMDeal = DocType("CRM Deal")
	CRMDealStatus = DocType("CRM Deal Status")

	query = (
		frappe.qb.from_(CRMDeal)
		.join(CRMDealStatus)
		.on(CRMDeal.status == CRMDealStatus.name)
		.select(CRMDeal.lost_reason.as_("reason"), Count("*").as_("count"))
		.where((Date(CRMDeal.creation).between(from_date, to_date)) & (CRMDealStatus.type == "Lost"))
		.groupby(CRMDeal.lost_reason)
		.having((CRMDeal.lost_reason.isnotnull()) & (CRMDeal.lost_reason != ""))
		.orderby(Count("*"), order=frappe.qb.desc)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Lost deal reasons"),
		"subtitle": _("Common reasons for losing deals"),
		"xAxis": {
			"title": _("Reason"),
			"key": "reason",
			"type": "category",
		},
		"yAxis": {
			"title": _("Count"),
		},
		"series": [
			{"name": "count", "type": "bar"},
		],
	}


def get_leads_by_source(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get lead data by source for the dashboard.
	[
		{ source: 'Website', count: 120 },
		{ source: 'Referral', count: 45 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder (safer, more maintainable)
	CRMLead = DocType("CRM Lead")

	query = (
		frappe.qb.from_(CRMLead)
		.select(IfNull(CRMLead.source, "Empty").as_("source"), Count("*").as_("count"))
		.where(Date(CRMLead.creation).between(from_date, to_date))
		.groupby(CRMLead.source)
		.orderby(Count("*"), order=frappe.qb.desc)
	)

	if user:
		query = query.where(CRMLead.lead_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Leads by source"),
		"subtitle": _("Lead generation channel analysis"),
		"categoryColumn": "source",
		"valueColumn": "count",
	}


def get_deals_by_source(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get deal data by source for the dashboard.
	[
		{ source: 'Website', count: 120 },
		{ source: 'Referral', count: 45 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder
	CRMDeal = DocType("CRM Deal")

	query = (
		frappe.qb.from_(CRMDeal)
		.select(IfNull(CRMDeal.source, "Empty").as_("source"), Count("*").as_("count"))
		.where(Date(CRMDeal.creation).between(from_date, to_date))
		.groupby(CRMDeal.source)
		.orderby(Count("*"), order=frappe.qb.desc)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Deals by source"),
		"subtitle": _("Deal generation channel analysis"),
		"categoryColumn": "source",
		"valueColumn": "count",
	}


def get_deals_by_territory(from_date: str | None = None, to_date: str | None = None, user: str | None = None):
	"""
	Get deal data by territory for the dashboard.
	[
		{ territory: 'North America', deals: 45, value: 2300000 },
		{ territory: 'Europe', deals: 30, value: 1500000 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder with complex aggregations
	CRMDeal = DocType("CRM Deal")

	query = (
		frappe.qb.from_(CRMDeal)
		.select(
			IfNull(CRMDeal.territory, "Empty").as_("territory"),
			Count("*").as_("deals"),
			Sum(Coalesce(CRMDeal.deal_value, 0) * IfNull(CRMDeal.exchange_rate, 1)).as_("value"),
		)
		.where(Date(CRMDeal.creation).between(from_date, to_date))
		.groupby(CRMDeal.territory)
		.orderby(Count("*"), order=frappe.qb.desc)
		.orderby(
			Sum(Coalesce(CRMDeal.deal_value, 0) * IfNull(CRMDeal.exchange_rate, 1)), order=frappe.qb.desc
		)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Deals by territory"),
		"subtitle": _("Geographic distribution of deals and revenue"),
		"xAxis": {
			"title": _("Territory"),
			"key": "territory",
			"type": "category",
		},
		"yAxis": {
			"title": _("Number of deals"),
		},
		"y2Axis": {
			"title": _("Deal value") + f" ({get_base_currency_symbol()})",
		},
		"series": [
			{"name": "deals", "type": "bar"},
			{"name": "value", "type": "line", "showDataPoints": True, "axis": "y2"},
		],
	}


def get_deals_by_salesperson(
	from_date: str | None = None, to_date: str | None = None, user: str | None = None
):
	"""
	Get deal data by salesperson for the dashboard.
	[
		{ salesperson: 'John Smith', deals: 45, value: 2300000 },
		{ salesperson: 'Jane Doe', deals: 30, value: 1500000 },
		...
	]
	"""
	if not from_date or not to_date:
		from_date = frappe.utils.get_first_day(from_date or frappe.utils.nowdate())
		to_date = frappe.utils.get_last_day(to_date or frappe.utils.nowdate())

	# Using Frappe Query Builder with LEFT JOIN
	CRMDeal = DocType("CRM Deal")
	User = DocType("User")

	query = (
		frappe.qb.from_(CRMDeal)
		.left_join(User)
		.on(User.name == CRMDeal.deal_owner)
		.select(
			IfNull(User.full_name, CRMDeal.deal_owner).as_("salesperson"),
			Count("*").as_("deals"),
			Sum(Coalesce(CRMDeal.deal_value, 0) * IfNull(CRMDeal.exchange_rate, 1)).as_("value"),
		)
		.where(Date(CRMDeal.creation).between(from_date, to_date))
		.groupby(CRMDeal.deal_owner)
		.orderby(Count("*"), order=frappe.qb.desc)
		.orderby(
			Sum(Coalesce(CRMDeal.deal_value, 0) * IfNull(CRMDeal.exchange_rate, 1)), order=frappe.qb.desc
		)
	)

	if user:
		query = query.where(CRMDeal.deal_owner == user)

	result = query.run(as_dict=True)

	return {
		"data": result or [],
		"title": _("Deals by salesperson"),
		"subtitle": _("Number of deals and total value per salesperson"),
		"xAxis": {
			"title": _("Salesperson"),
			"key": "salesperson",
			"type": "category",
		},
		"yAxis": {
			"title": _("Number of deals"),
		},
		"y2Axis": {
			"title": _("Deal value") + f" ({get_base_currency_symbol()})",
		},
		"series": [
			{"name": "deals", "type": "bar"},
			{"name": "value", "type": "line", "showDataPoints": True, "axis": "y2"},
		],
	}


def get_base_currency_symbol():
	"""
	Get the base currency symbol from the system settings.
	"""
	base_currency = frappe.db.get_single_value("FCRM Settings", "currency") or "USD"
	return frappe.db.get_value("Currency", base_currency, "symbol") or ""


# --- Snapp Pay acquisition dashboard -------------------------------------
# These charts intentionally use CRM Lead as the funnel source. The upstream
# dashboard is deal-centric and therefore does not describe our acquisition flow.
def _lead_scope(user=None, alias="l"):
	roles = set(frappe.get_roles(frappe.session.user))
	params = {}
	conditions = []
	team_role = frappe.db.get_value("User", frappe.session.user, "custom_team_role_fa")
	if "System Manager" in roles or frappe.session.user == "ali.fadaei@snapppay.ir":
		if user:
			conditions.append(f"{alias}.lead_owner = %(scope_user)s")
			params["scope_user"] = user
	elif "Sales Manager" in roles:
		conditions.append(f"coalesce({alias}.custom_do_not_contact,0) = 0")
		team_users = tuple(dict.fromkeys([
			frappe.session.user,
			*frappe.get_all(
				"User",
				filters={"enabled": 1, "custom_team_manager": frappe.session.user},
				pluck="name",
			),
		]))
		if user and user in team_users:
			conditions.append(f"{alias}.lead_owner = %(scope_user)s")
			params["scope_user"] = user
		elif user:
			conditions.append("1 = 0")
		else:
			conditions.append(f"{alias}.lead_owner IN %(scope_team)s")
			params["scope_team"] = team_users
	else:
		conditions.append(f"coalesce({alias}.custom_do_not_contact,0) = 0")
		conditions.append(f"{alias}.lead_owner = %(scope_user)s")
		params["scope_user"] = frappe.session.user
	return (" AND " + " AND ".join(conditions) if conditions else ""), params


def _lead_cohort_date(alias="l"):
	"""Date a lead entered its current owner's workload.

	Discovery can predate assignment by months, especially for the Platform team.  A
	manager dashboard filtered by discovery date therefore hid newly assigned work.
	Use the latest assignment to the current owner and fall back to discovery only
	for unassigned leads.
	"""
	return f"""date(coalesce((
		SELECT max(t.creation) FROM `tabToDo` t
		WHERE t.reference_type='CRM Lead' AND t.reference_name={alias}.name
		AND t.allocated_to={alias}.lead_owner AND t.status<>'Cancelled'
	), {alias}.custom_first_seen_at, {alias}.creation))"""


def _lead_period(alias="l"):
	return f"{_lead_cohort_date(alias)} BETWEEN %(from_date)s AND %(to_date)s"


def _lead_number(title, statuses, from_date, to_date, user=None, *, definition=None, queue=None):
	scope, params = _lead_scope(user)
	params.update({"statuses": tuple(statuses)})
	value = frappe.db.sql("""SELECT count(*) FROM `tabCRM Lead` l
		WHERE l.status IN %(statuses)s""" + scope, params)[0][0]
	return {
		"title": title,
		"tooltip": definition or title,
		"definition": definition or title,
		"queue": queue,
		"action_label": "مشاهده لیدها" if queue else None,
		"value": value or 0,
		"delta": 0,
		"deltaSuffix": "%",
	}


def _dashboard_audience(user=None):
	"""Return specialist, selected user, team, or organization dashboard scope."""
	roles = set(frappe.get_roles(frappe.session.user))
	if "Sales User" in roles and not ({"Sales Manager", "System Manager"} & roles):
		return "specialist"
	if user:
		return "selected"
	if "System Manager" in roles:
		return "organization"
	return "team"


def _audience_text(user, **copies):
	return copies.get(_dashboard_audience(user)) or copies.get("team") or next(iter(copies.values()))


def get_waiting_manager(from_date=None, to_date=None, user=None):
	return _lead_number("در انتظار بررسی مدیر", ["در انتظار بررسی مدیر"], from_date, to_date, user, definition="لیدهایی که هنوز مدیر مسیر بعدی آن‌ها را تعیین نکرده است.", queue="waiting_manager")


def get_ready_assignment(from_date=None, to_date=None, user=None):
	return _lead_number("آماده تخصیص", ["آماده تخصیص"], from_date, to_date, user, definition="لیدهای تأییدشده‌ای که هنوز به کارشناس تخصیص داده نشده‌اند.", queue="ready_assignment")


def get_active_sales_leads(from_date=None, to_date=None, user=None):
	title = _audience_text(user, specialist="کارهای فعال من", selected="کارهای فعال کاربر انتخاب‌شده", team="لیدهای فعال تیم", organization="لیدهای فعال")
	definition = _audience_text(user, specialist="لیدهای فعال شما از زمان تخصیص تا مذاکره یا انتظار برای پیگیری بعدی.", selected="لیدهای فعال کاربر انتخاب‌شده از تخصیص تا مذاکره یا انتظار پیگیری.", team="لیدهای فعال اعضای تیم از تخصیص تا مذاکره یا انتظار پیگیری.", organization="همه لیدهای فعال از تخصیص تا مذاکره یا انتظار پیگیری.")
	return _lead_number(title, ["تخصیص داده شده", "تلاش برای تماس", "تماس اولیه انجام شد", "در حال مذاکره", "در انتظار پیگیری"], from_date, to_date, user, definition=definition, queue="active")


def get_contract_pipeline(from_date=None, to_date=None, user=None):
	title = _audience_text(user, specialist="قراردادهای من", selected="قراردادهای کاربر انتخاب‌شده", team="قراردادهای تیم", organization="قراردادها")
	return _lead_number(title, ["پیش‌نویس قرارداد تأیید شد", "قرارداد ارسال شد", "قرارداد امضا و دریافت شد"], from_date, to_date, user, definition="لیدهایی که وارد پیش‌نویس، ارسال یا امضای قرارداد شده‌اند.", queue="contract")


def get_activated_merchants(from_date=None, to_date=None, user=None):
	title = _audience_text(user, specialist="فعال‌شده‌های من", selected="فعال‌شده‌های کاربر انتخاب‌شده", team="فعال‌شده‌های تیم", organization="فعال‌شده‌ها")
	return _lead_number(title, ["فعال‌سازی تکمیل شد", "نمایش در اپلیکیشن"], from_date, to_date, user, definition="مرچنت‌هایی که فعال‌سازی آن‌ها تکمیل شده یا در اپلیکیشن نمایش داده می‌شوند.", queue="activated")


def get_untouched_assigned(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	value = frappe.db.sql("""SELECT count(*) FROM `tabCRM Lead` l
		WHERE coalesce(l.lead_owner,'')<>'' AND coalesce(l.custom_touched,0)=0
		AND l.status='تخصیص داده شده'""" + scope, params)[0][0]
	audience = _dashboard_audience(user)
	title = _audience_text(user, specialist="بدون اولین اقدام", selected="بدون اقدام کاربر انتخاب‌شده", team="بدون اقدام اولیه تیم", organization="بدون اقدام اولیه")
	definition = _audience_text(user, specialist="لیدهای تخصیص‌یافته‌ای که هنوز هیچ تماس یا نتیجه‌ای برایشان ثبت نکرده‌اید؛ توقف فنی و صف مدیر محاسبه نمی‌شود.", selected="لیدهای تخصیص‌یافته به کاربر انتخاب‌شده که هنوز اولین اقدام ندارند؛ توقف فنی و صف مدیر محاسبه نمی‌شود.", team="لیدهای تخصیص‌یافته به تیم که هنوز اولین اقدام ندارند؛ توقف فنی و صف مدیر محاسبه نمی‌شود.", organization="لیدهای تخصیص‌یافته‌ای که هنوز اولین اقدام ندارند؛ توقف فنی و صف مدیر محاسبه نمی‌شود.")
	return {"title":title,"tooltip":definition,"definition":definition,"queue":"untouched","action_label":"شروع پیگیری" if audience == "specialist" else "مشاهده لیدها","value":value or 0,"delta":0,"deltaSuffix":"%"}


def get_overdue_followups(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	value = frappe.db.sql("""SELECT count(*) FROM `tabCRM Lead` l
		WHERE coalesce(l.custom_followup_overdue,0)=1""" + scope, params)[0][0]
	audience = _dashboard_audience(user)
	title = _audience_text(user, specialist="پیگیری‌های عقب‌افتاده من", selected="عقب‌افتاده‌های کاربر انتخاب‌شده", team="پیگیری‌های عقب‌افتاده تیم", organization="پیگیری‌های عقب‌افتاده")
	definition = _audience_text(user, specialist="زمان اقدام بعدی گذشته و لید هنوز نهایی یا در توقف فنی نیست. این صف باید در اولویت امروز شما باشد.", selected="زمان اقدام بعدی این لیدها گذشته و هنوز نهایی یا در توقف فنی نیستند.", team="زمان اقدام بعدی این لیدهای تیم گذشته و هنوز نهایی یا در توقف فنی نیستند.", organization="زمان اقدام بعدی این لیدها گذشته و هنوز نهایی یا در توقف فنی نیستند.")
	return {"title":title,"tooltip":definition,"definition":definition,"queue":"overdue","action_label":"رسیدگی به عقب‌افتاده‌ها" if audience == "specialist" else "مشاهده لیدها","value":value or 0,"delta":0,"deltaSuffix":"%"}


def _milestone_rank_sql(alias="l"):
	"""Return SQL for the highest direct-sales milestone ever reached."""
	def rank(field):
		return f"""case {field}
			when 'آماده تخصیص' then 1 when 'تخصیص داده شده' then 2
			when 'تلاش برای تماس' then 3 when 'تماس اولیه انجام شد' then 3
			when 'در انتظار پیگیری' then 3 when 'در حال مذاکره' then 4
			when 'پیش‌نویس قرارداد تأیید شد' then 5 when 'قرارداد ارسال شد' then 6
			when 'قرارداد امضا و دریافت شد' then 7 when 'فعال‌سازی در حال انجام' then 8
			when 'فعال‌سازی تکمیل شد' then 9 when 'نمایش در اپلیکیشن' then 10 else 0 end"""
	return f"""greatest(
		{rank(f'{alias}.status')},
		coalesce((select max({rank('h.`to`')}) from `tabCRM Status Change Log` h where h.parent={alias}.name),0),
		case when coalesce({alias}.custom_touched,0)=1 then 3 else 0 end,
		case when {alias}.custom_draft_approved_at is not null then 5 else 0 end,
		case when {alias}.custom_contract_sent_at is not null then 6 else 0 end,
		case when {alias}.custom_contract_signed_at is not null then 7 else 0 end,
		case when {alias}.custom_activated_at is not null then 9 else 0 end,
		case when {alias}.custom_app_visible_at is not null then 10 else 0 end)"""


def get_acquisition_funnel(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	rank = _milestone_rank_sql("l")
	row = frappe.db.sql("""SELECT count(*) total,
		sum(milestone>=1) manager_approved, sum(milestone>=2) assigned,
		sum(milestone>=3) touched, sum(milestone>=4) negotiating,
		sum(milestone>=5) draft_approved, sum(milestone>=6) contract_sent,
		sum(milestone>=7) contract_signed, sum(milestone>=8) activation_started,
		sum(milestone>=9) activation_completed, sum(milestone>=10) live
		FROM (SELECT """ + rank + """ milestone FROM `tabCRM Lead` l
		WHERE """ + _lead_period("l") + scope + ") funnel", params, as_dict=True)[0]
	steps = [
		("ورود به CRM", "total"), ("تأیید مدیر", "manager_approved"),
		("تخصیص به کارشناس", "assigned"), ("اولین اقدام ثبت‌شده", "touched"),
		("مذاکره", "negotiating"), ("تأیید پیش‌نویس", "draft_approved"),
		("ارسال قرارداد", "contract_sent"), ("دریافت قرارداد امضاشده", "contract_signed"),
		("شروع فعال‌سازی", "activation_started"), ("تکمیل فعال‌سازی", "activation_completed"),
		("نمایش در اپ", "live"),
	]
	total = int(row.total or 0) or 1
	rows, previous = [], None
	for label, key in steps:
		count = int(row.get(key) or 0)
		rows.append({"stage": label, "count": count, "rate": round(count*100/total, 1),
			"step_rate": round(count*100/previous, 1) if previous not in (None, 0) else (100 if previous is None else 0),
			"dropoff": max(0, (previous or count)-count)})
		previous = count
	return {"data": rows, "title": "فانل واقعی جذب", "subtitle": "بر پایه بالاترین مرحله ثبت‌شده؛ بازگشت فنی یا مدیریتی پیشرفت قبلی را حذف نمی‌کند", "xAxis": {"title": "مرحله", "key": "stage", "type": "category"}, "yAxis": {"title": "تعداد لید"}, "swapXY": True, "series": [{"name": "count", "type": "bar", "echartOptions": {"colorBy": "data"}}]}


def get_pipeline_outcomes(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	rows = frappe.db.sql("""SELECT case
		when l.custom_manager_reason='قبلاً قرارداد فعال دارد' then 'قبلاً فعال؛ عدم پیگیری'
		when l.status='در انتظار بررسی مدیر' then 'در انتظار تصمیم مدیر'
		when l.status='نیازمند بررسی مجدد سایت' then 'توقف فنی: اعتبارسنجی'
		when l.status='نیازمند تکمیل مجدد اطلاعات' then 'توقف فنی: وریفیکیشن'
		when l.status='اضافه شدن به جذب انبوه' then 'ارجاع به جذب انبوه'
		when l.status='مختومه بدون جذب' then 'رد فروش مستقیم'
		when l.status='قبلاً فعال شده — عدم پیگیری' then 'قبلاً فعال؛ عدم پیگیری'
		else coalesce(l.status,'نامشخص') end state, count(*) count
		FROM `tabCRM Lead` l WHERE """ + _lead_period("l") + scope +
		" GROUP BY state ORDER BY count DESC", params, as_dict=True)
	data = [{"مسیر": row.state, "تعداد": int(row.count or 0)} for row in rows or []]
	return {"data": data, "title": "وضعیت فعلی و خروجی مسیرها", "subtitle": "همه مراحل جاری و شاخه‌های توقف فنی، جذب انبوه، رد و فعال‌بودن قبلی", "xAxis": {"title": "مسیر", "key": "مسیر", "type": "category"}, "yAxis": {"title": "تعداد"}, "series": [{"name": "تعداد", "type": "bar"}]}


def get_leads_by_salesperson(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	rank = _milestone_rank_sql("l")
	rows = frappe.db.sql("""SELECT salesperson, count(*) assigned,
		sum(milestone>=3) touched, sum(milestone>=4) negotiating,
		sum(milestone>=5) draft_approved, sum(milestone>=6) contract_sent,
		sum(milestone>=7) signed, sum(milestone>=9) activated, sum(milestone>=10) live
		FROM (SELECT coalesce(u.full_name,l.lead_owner,'بدون مسئول') salesperson,
		""" + rank + """ milestone FROM `tabCRM Lead` l
		JOIN `tabUser` u ON u.name=l.lead_owner AND u.custom_team_role_fa in ('کارشناس جذب','کارشناس پلتفرم')
		WHERE """ + _lead_period("l") + scope + ") performance GROUP BY salesperson ORDER BY assigned DESC", params, as_dict=True)
	labels = {"salesperson":"کارشناس","assigned":"تخصیص","touched":"اقدام اولیه","negotiating":"مذاکره","draft_approved":"تأیید پیش‌نویس","contract_sent":"ارسال قرارداد","signed":"قرارداد امضاشده","activated":"فعال‌شده","live":"نمایش در اپ"}
	data = [{labels[key]: int(row.get(key) or 0) if key != "salesperson" else row.get(key) for key in labels} for row in rows or []]
	series = tuple(labels[key] for key in labels if key != "salesperson")
	return {"data": data, "title": "فانل عملکرد کارشناسان", "subtitle": "بالاترین مرحله طی‌شده هر لید؛ حتی پس از بازگشت برای بررسی مجدد", "xAxis": {"title": "کارشناس", "key": "کارشناس", "type": "category"}, "yAxis": {"title": "تعداد"}, "series": [{"name": x, "type": "bar"} for x in series]}


@frappe.whitelist()
@sales_user_only
def get_sales_scoreboard(from_date=None, to_date=None, user=None):
	"""Public team scoreboard with outcome-weighted, auditable scoring.

	The board intentionally ignores the normal per-user lead scope: every authenticated
	sales user may compare team results. It exposes aggregates only, never lead details.
	A lead contributes its highest reached milestone, so intermediate status updates do
	not inflate the score. Priority weights acknowledge that leads do not have equal value.
	"""
	params = {"from_date": from_date, "to_date": to_date}
	rows = frappe.db.sql("""SELECT
		l.lead_owner user_id,
		coalesce(nullif(u.full_name,''), l.lead_owner) salesperson,
		coalesce(nullif(u.custom_owning_vertical,''), 'بدون ورتیکال') vertical,
		sum(case when (date(coalesce(a.assigned_at,l.custom_first_seen_at,l.creation)) between %(from_date)s and %(to_date)s or coalesce(ev.event_points,0)>0)
			and l.status not in ('نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات') then 1 else 0 end) assigned,
		sum(l.status in ('نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات')) technical_hold,
		sum(coalesce(ev.event_points,0)>=1) touched,
		sum(coalesce(ev.event_points,0)>=1 and coalesce(nullif(l.custom_negotiation_result,''),'')<>'') documented,
		sum((date(coalesce(a.assigned_at,l.custom_first_seen_at,l.creation)) between %(from_date)s and %(to_date)s or coalesce(ev.event_points,0)>0)
			and l.custom_next_action_at is not null and l.custom_next_action_at<now()
			and l.status not in ('نمایش در اپلیکیشن','مختومه بدون جذب','اضافه شدن به جذب انبوه','قبلاً فعال شده — عدم پیگیری','نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات')) overdue,
		sum(coalesce(ev.event_points,0)>=5) negotiating,
		sum(coalesce(ev.event_points,0)>=30) signed,
		sum(coalesce(ev.event_points,0)>=45) activated,
		sum(coalesce(ev.event_points,0)>=60) live,
		avg(case when l.custom_first_touched_at is not null and date(l.custom_first_touched_at) between %(from_date)s and %(to_date)s then
			greatest(0,timestampdiff(SECOND,coalesce(l.custom_first_seen_at,l.creation),l.custom_first_touched_at)/86400.0)
			else null end) first_touch_days,
		sum(coalesce(ev.event_points,0) *
			(case upper(coalesce(l.custom_priority_tier,''))
				when 'P1' then 1.30 when 'P2' then 1.15 when 'P3' then 1.00
				when 'HIGH' then 1.30 when 'MEDIUM' then 1.00 when 'LOW' then 0.80
				else 1.00 end)) weighted_score
		FROM `tabUser` u
		LEFT JOIN `tabCRM Lead` l ON l.lead_owner=u.name AND coalesce(l.custom_do_not_contact,0)=0
		LEFT JOIN (
			SELECT reference_name,allocated_to,min(creation) assigned_at FROM `tabToDo`
			WHERE reference_type='CRM Lead' AND status<>'Cancelled'
			GROUP BY reference_name,allocated_to
		) a ON a.reference_name=l.name AND a.allocated_to=u.name
		LEFT JOIN (
			SELECT q.name,
				greatest(
					coalesce(max(case
						when s.`to`='نمایش در اپلیکیشن' then 60
						when s.`to`='فعال‌سازی تکمیل شد' then 45
						when s.`to`='فعال‌سازی در حال انجام' then 36
						when s.`to`='قرارداد امضا و دریافت شد' then 30
						when s.`to`='قرارداد ارسال شد' then 18
						when s.`to`='پیش‌نویس قرارداد تأیید شد' then 12
						when s.`to` in ('در حال مذاکره','در انتظار پیگیری') then 5
						when s.`to` in ('تماس اولیه انجام شد','تلاش برای تماس') then 1 else 0 end),0),
					case when date(q.custom_app_visible_at) between %(from_date)s and %(to_date)s then 60 else 0 end,
					case when date(q.custom_activated_at) between %(from_date)s and %(to_date)s then 45 else 0 end,
					case when date(q.custom_contract_signed_at) between %(from_date)s and %(to_date)s then 30 else 0 end,
					case when date(q.custom_contract_sent_at) between %(from_date)s and %(to_date)s then 18 else 0 end,
					case when date(q.custom_draft_approved_at) between %(from_date)s and %(to_date)s then 12 else 0 end,
					case when date(q.custom_first_touched_at) between %(from_date)s and %(to_date)s then 1 else 0 end
				) event_points
			FROM `tabCRM Lead` q LEFT JOIN `tabCRM Status Change Log` s ON s.parent=q.name
				AND date(s.to_date) between %(from_date)s and %(to_date)s
			GROUP BY q.name,q.custom_app_visible_at,q.custom_activated_at,q.custom_contract_signed_at,
				q.custom_contract_sent_at,q.custom_draft_approved_at,q.custom_first_touched_at
		) ev ON ev.name=l.name
		WHERE u.enabled=1 AND u.custom_team_role_fa in ('کارشناس جذب','کارشناس پلتفرم')
		GROUP BY l.lead_owner,u.full_name,u.custom_owning_vertical
		ORDER BY weighted_score DESC, live DESC, activated DESC, signed DESC, touched DESC""", params, as_dict=True)

	data = []
	for rank, row in enumerate(rows or [], 1):
		assigned = int(row.assigned or 0)
		touched = int(row.touched or 0)
		live = int(row.live or 0)
		data.append({
			"rank": rank,
			"salesperson": row.salesperson,
			"vertical": row.vertical,
			"assigned": assigned,
			"technical_hold": int(row.technical_hold or 0),
			"touched": touched,
			"documented": int(row.documented or 0),
			"documentation_rate": round(int(row.documented or 0) * 100 / touched, 1) if touched else 0,
			"overdue": int(row.overdue or 0),
			"negotiating": int(row.negotiating or 0),
			"signed": int(row.signed or 0),
			"activated": int(row.activated or 0),
			"live": live,
			"touch_rate": round(touched * 100 / assigned, 1) if assigned else 0,
			"conversion_rate": round(live * 100 / assigned, 1) if assigned else 0,
			"first_touch_days": round(float(row.first_touch_days), 1) if row.first_touch_days is not None else None,
			"score": round(float(row.weighted_score or 0), 1),
		})
	return {
		"data": data,
		"title": "جدول امتیازات تیم جذب",
		"subtitle": "رتبه‌بندی بر پایه بالاترین خروجی هر لید و وزن اولویت؛ نرخ تبدیل و سرعت تماس برای شفافیت جدا نمایش داده می‌شوند.",
		"score_help": "تماس ۱، مذاکره ۵، تأیید پیش‌نویس ۱۲، ارسال قرارداد ۱۸، قرارداد امضاشده ۳۰، فعال‌سازی ۴۵ و نمایش در اپ ۶۰ امتیاز. ضریب اولویت: P1=۱٫۳۰، P2=۱٫۱۵، P3=۱، Low=۰٫۸۰.",
	}


def get_manager_decision_reasons(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	rows = frappe.db.sql("""SELECT concat(custom_manager_decision,
		case when coalesce(nullif(custom_manager_reason,''),'')='' then '' else concat(' — ',custom_manager_reason) end) reason, count(*) count
		FROM `tabCRM Lead` l WHERE """ + _lead_period("l") + """
		AND custom_manager_decision <> 'در انتظار تصمیم'""" + scope + " GROUP BY custom_manager_decision,custom_manager_reason ORDER BY count DESC", params, as_dict=True)
	return {"data": rows or [], "title": "تصمیم‌ها و دلایل مدیر", "subtitle": "اقدام مدیر همراه با دلیل مرتبط؛ تأیید و اساین بدون دلیل نمایش داده می‌شود", "categoryColumn": "reason", "valueColumn": "count"}


def get_negotiation_results(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	rows = frappe.db.sql("""SELECT coalesce(nullif(custom_negotiation_result,''),'ثبت‌نشده') result,count(*) count
		FROM `tabCRM Lead` l WHERE """ + _lead_period("l") + """
		AND coalesce(l.custom_touched,0)=1""" + scope + " GROUP BY custom_negotiation_result ORDER BY count DESC",params,as_dict=True)
	return {"data":rows or [],"title":"نتیجه مذاکرات","subtitle":"خروجی ثبت‌شده برای لیدهای تماس‌گرفته‌شده","categoryColumn":"result","valueColumn":"count"}


def get_stage_aging(from_date=None, to_date=None, user=None):
	scope, params = _lead_scope(user)
	params.update({"from_date": from_date, "to_date": to_date})
	history = frappe.db.sql("""SELECT coalesce((select nullif(hu.full_name,'') from `tabToDo` ht
		join `tabUser` hu on hu.name=ht.allocated_to where ht.reference_type='CRM Lead'
		and ht.reference_name=l.name and ht.creation<=s.to_date order by ht.creation desc limit 1),
		'صف مدیر/بدون مسئول') salesperson,
		s.from stage, s.duration/86400.0 days
		FROM `tabCRM Status Change Log` s
		JOIN `tabCRM Lead` l ON l.name=s.parent
		JOIN `tabUser` u ON u.name=l.lead_owner AND u.custom_team_role_fa in ('کارشناس جذب','کارشناس پلتفرم')
		WHERE """ + _lead_period("l") + """
		AND coalesce(s.duration,0)>0""" + scope, params, as_dict=True)
	current = frappe.db.sql("""SELECT coalesce(u.full_name,l.lead_owner,'بدون مسئول') salesperson,
		l.status stage, timestampdiff(SECOND,coalesce(max(s.to_date),l.creation),now())/86400.0 days
		FROM `tabCRM Lead` l JOIN `tabUser` u ON u.name=l.lead_owner AND u.custom_team_role_fa in ('کارشناس جذب','کارشناس پلتفرم')
		LEFT JOIN `tabCRM Status Change Log` s ON s.parent=l.name
		WHERE """ + _lead_period("l") + scope +
		" GROUP BY l.name,u.full_name,l.lead_owner,l.status,l.creation", params, as_dict=True)
	stage_order = ['در انتظار بررسی مدیر','آماده تخصیص','تخصیص داده شده','تلاش برای تماس','تماس اولیه انجام شد','در حال مذاکره','در انتظار پیگیری','نیازمند بررسی مجدد سایت','نیازمند تکمیل مجدد اطلاعات','پیش‌نویس قرارداد تأیید شد','قرارداد ارسال شد','قرارداد امضا و دریافت شد','فعال‌سازی در حال انجام','فعال‌سازی تکمیل شد','نمایش در اپلیکیشن']
	values = {}
	people = []
	selected_person = frappe.db.get_value("User", user, "full_name") if user else None
	for item in history + current:
		if not item.stage or item.stage not in stage_order: continue
		if selected_person and item.salesperson != selected_person: continue
		if item.salesperson not in people: people.append(item.salesperson)
		values.setdefault((item.stage,item.salesperson), []).append(float(item.days or 0))
	rows = []
	for stage in stage_order:
		row = {"stage": stage}
		for person in people:
			days = values.get((stage,person), [])
			row[person] = round(sum(days)/len(days),1) if days else 0
		if any(row.get(person) for person in people): rows.append(row)
	return {"data":rows,"title":"زمان ماندگاری در مراحل به تفکیک کارشناس","subtitle":"میانگین روز حضور در هر مرحله؛ شامل مراحل تکمیل‌شده و مرحله فعلی", "xAxis":{"title":"مرحله","key":"stage","type":"category"},"yAxis":{"title":"میانگین روز"},"series":[{"name":person,"type":"bar"} for person in people]}


def get_deal_status_change_counts(
	from_date: str | None = None,
	to_date: str | None = None,
	deal_conds: str = "",
	filters: dict | None = None,
):
	"""
	Get count of each status change (to) for each deal, excluding deals with current status type 'Lost'.
	Order results by status position.
	Returns:
	[
	  {"status": "Qualification", "count": 120},
	  {"status": "Negotiation", "count": 85},
	  ...
	]
	"""
	# Using Frappe Query Builder with multiple JOINs and table aliases
	CRMStatusChangeLog = DocType("CRM Status Change Log")
	CRMDeal = DocType("CRM Deal")
	CurrentStatus = DocType("CRM Deal Status").as_("s")
	TargetStatus = DocType("CRM Deal Status").as_("st")

	query = (
		frappe.qb.from_(CRMStatusChangeLog)
		.join(CRMDeal)
		.on(CRMStatusChangeLog.parent == CRMDeal.name)
		.join(CurrentStatus)
		.on(CRMDeal.status == CurrentStatus.name)
		.join(TargetStatus)
		.on(CRMStatusChangeLog.to == TargetStatus.name)
		.select(CRMStatusChangeLog.to.as_("stage"), Count("*").as_("count"))
		.where(
			(CRMStatusChangeLog.to.isnotnull())
			& (CRMStatusChangeLog.to != "")
			& (CurrentStatus.type != "Lost")
			& (Date(CRMDeal.creation).between(from_date, to_date))
		)
		.groupby(CRMStatusChangeLog.to, TargetStatus.position)
		.orderby(TargetStatus.position)
	)

	# Handle optional user filter if deal_conds contains user condition
	if filters and filters.get("user"):
		query = query.where(CRMDeal.deal_owner == filters["user"])

	result = query.run(as_dict=True)
	return result or []

