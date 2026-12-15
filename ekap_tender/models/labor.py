from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

from .calculation import labor_cost

LABOR_RATE_FIELDS = ("gross_minimum_wage",)


class EkapLaborRate(models.Model):
    """Minimum gross wage of a period (the base of the labour floor).

    Kept as a dated record instead of a field on the calculation so a tender bid in
    2027 is checked against the wage that was valid THEN.
    """

    _name = "ekap.labor.rate"
    _description = "Minimum Wage Period"
    _order = "date_from desc"

    name = fields.Char(compute="_compute_name", store=True)
    gross_minimum_wage = fields.Monetary(string="Gross Minimum Wage", required=True)
    date_from = fields.Date(required=True)
    date_to = fields.Date()
    source = fields.Char(required=True, help="e.g. Minimum Wage Fixing Commission decision / Official Gazette.")
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", string="Currency"
    )
    active = fields.Boolean(default=True)
    note = fields.Text()

    _period_valid = models.Constraint(
        "CHECK(date_to IS NULL OR date_to >= date_from)",
        "The end date cannot precede the start date.",
    )
    _unique_date_from_company = models.Constraint(
        "unique(date_from, company_id)",
        "Two minimum wage periods cannot share the same start date.",
    )
    _gross_wage_positive = models.Constraint(
        "CHECK(gross_minimum_wage > 0)",
        "The gross minimum wage must be positive.",
    )

    @api.constrains("date_from", "date_to", "company_id")
    def _check_period_overlap(self):
        for rate in self:
            domain = [
                ("id", "!=", rate.id),
                ("company_id", "=", rate.company_id.id),
                "|",
                ("date_to", "=", False),
                ("date_to", ">=", rate.date_from),
            ]
            if rate.date_to:
                domain.append(("date_from", "<=", rate.date_to))
            if self.search_count(domain):
                raise UserError(
                    _(
                        "A second minimum wage period exists over the same dates. "
                        "Update the existing record or narrow the date range."
                    )
                )

    @api.depends("date_from", "date_to", "gross_minimum_wage")
    def _compute_name(self):
        for rate in self:
            rate.name = "%s → %s" % (rate.date_from, rate.date_to or "…")

    @api.model
    def get_rate(self, date=None, company=None):
        """The wage valid on ``date``; raises when the period is not defined."""
        date = date or fields.Date.context_today(self)
        company = company or self.env.company
        rate = self.search(
            [
                ("company_id", "=", company.id),
                ("date_from", "<=", date),
                "|",
                ("date_to", "=", False),
                ("date_to", ">=", date),
            ],
            limit=1,
        )
        if not rate:
            raise UserError(
                _("No minimum wage period is defined (%s). The labour calculation cannot run.", date)
            )
        return rate


class EkapLaborCalc(models.Model):
    """The labour floor of a tender: the arithmetic of the KİK labour module.

    KGT 79.7: for personnel-based tenders the KİK tool is mandatory and its output
    (3% contract and general expenses included) is the minimum unit price. This
    record mirrors that arithmetic so the bid can be checked before submission.
    """

    _name = "ekap.labor.calc"
    _description = "Labour Minimum Cost Calculation"
    _order = "id desc"

    name = fields.Char(compute="_compute_name", store=True)
    tender_id = fields.Many2one("ekap.tender", string="Tender", ondelete="set null")
    rate_id = fields.Many2one(
        "ekap.labor.rate",
        string="Minimum Wage Period",
        required=True,
        default=lambda self: self._default_rate(),
    )
    worker_count = fields.Integer(string="Worker Count", default=1, required=True)
    month_count = fields.Integer(string="Duration (Months)", default=12, required=True)
    employer_ss_reduction = fields.Boolean(
        string="5-Point Reduction",
        default=True,
        help="Law 5510: a 5-point reduction applies to the employer social security share.",
    )
    transport_monthly = fields.Monetary(string="Transport (Monthly)")
    clothing_yearly = fields.Monetary(string="Clothing (Yearly)")
    overtime_hours_monthly = fields.Float(string="Overtime (Hours/Month)", digits=(6, 1))
    overtime_coefficient = fields.Float(string="Overtime Coefficient", digits=(4, 2), default=1.5)
    monthly_working_hours = fields.Integer(string="Monthly Working Hours", default=225)

    employer_social_security = fields.Monetary(
        compute="_compute_cost", string="Employer Social Security"
    )
    meal = fields.Monetary(compute="_compute_cost", string="Meal")
    clothing_monthly = fields.Monetary(
        compute="_compute_cost", string="Clothing (Monthly)"
    )
    overtime = fields.Monetary(compute="_compute_cost", string="Overtime")
    total_without_profit = fields.Monetary(
        compute="_compute_cost", string="Total Without Profit"
    )
    contract_overhead = fields.Monetary(
        compute="_compute_cost", string="Contract + Overhead (3%)"
    )
    minimum_unit_cost = fields.Monetary(
        compute="_compute_cost", string="Minimum Monthly Cost (worker/month)"
    )
    minimum_hourly_cost = fields.Monetary(
        compute="_compute_cost", string="Minimum Hourly Cost"
    )
    total_minimum_cost = fields.Monetary(
        compute="_compute_cost", string="Total Minimum Cost"
    )
    parameter_warning = fields.Char(
        compute="_compute_cost", string="Parameter Check"
    )

    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    currency_id = fields.Many2one(
        "res.currency", related="company_id.currency_id", string="Currency"
    )
    note = fields.Text()

    _worker_count_positive = models.Constraint(
        "CHECK(worker_count > 0)",
        "The worker count must be at least 1.",
    )
    _month_count_positive = models.Constraint(
        "CHECK(month_count > 0)",
        "The duration must be at least 1 month.",
    )
    _monthly_hours_positive = models.Constraint(
        "CHECK(monthly_working_hours > 0)",
        "The monthly working hours must be positive.",
    )
    _extra_costs_non_negative = models.Constraint(
        "CHECK(transport_monthly >= 0 AND clothing_yearly >= 0 "
        "AND overtime_hours_monthly >= 0 AND overtime_coefficient >= 0)",
        "Transport, clothing, overtime hours and overtime coefficient cannot be "
        "negative.",
    )

    @api.constrains("company_id", "tender_id")
    def _check_tender_company(self):
        for calc in self:
            if calc.tender_id and calc.company_id != calc.tender_id.company_id:
                raise ValidationError(
                    _(
                        "The labour calculation must belong to the same company "
                        "as the tender."
                    )
                )

    @api.model
    def _default_rate(self):
        try:
            return self.env["ekap.labor.rate"].get_rate(company=self.env.company)
        except UserError:
            return self.env["ekap.labor.rate"]

    @api.onchange("tender_id")
    def _onchange_tender_id(self):
        if self.tender_id:
            self.company_id = self.tender_id.company_id

    @api.depends("rate_id", "rate_id.name", "worker_count", "month_count")
    def _compute_name(self):
        for calc in self:
            calc.name = _("%(rate)s · %(workers)s worker(s) · %(months)s month(s)") % {
                "rate": calc.rate_id.name or "—",
                "workers": calc.worker_count,
                "months": calc.month_count,
            }

    def _rate_codes(self):
        self.ensure_one()
        employer_code = (
            "EMPLOYER_SS_REDUCED"
            if self.employer_ss_reduction
            else "EMPLOYER_SS_FULL"
        )
        return (
            employer_code,
            "EMPLOYER_UNEMPLOYMENT",
            "MEAL_RATE",
            "CONTRACT_OVERHEAD",
        )

    def _rates(self):
        """Read the labour parameters on the tender's rate date.

        Missing values come back as ``False`` so the screen stays readable; the
        hard submission check is in ``ekap.bid._check_required_parameters``.
        """
        self.ensure_one()
        Params = self.env["ekap.parameter"]
        date = (
            self.tender_id._get_rate_date()
            if self.tender_id
            else fields.Date.context_today(self)
        )
        return {
            code: Params.get_value_or_false(
                code, date=date, company=self.company_id, fallback=True
            )
            for code in self._rate_codes()
        }

    def _zero_costs(self):
        self.employer_social_security = self.meal = self.clothing_monthly = 0.0
        self.overtime = self.total_without_profit = self.contract_overhead = 0.0
        self.minimum_unit_cost = self.minimum_hourly_cost = 0.0
        self.total_minimum_cost = 0.0

    @api.depends(
        "rate_id.gross_minimum_wage",
        "company_id",
        "tender_id.rate_date",
        "tender_id.bid_deadline",
        "tender_id.announcement_date",
        "worker_count",
        "month_count",
        "employer_ss_reduction",
        "transport_monthly",
        "clothing_yearly",
        "overtime_hours_monthly",
        "overtime_coefficient",
        "monthly_working_hours",
    )
    def _compute_cost(self):
        for calc in self:
            calc.parameter_warning = False
            if not calc.rate_id or not calc.worker_count or not calc.month_count:
                calc._zero_costs()
                continue
            rates = calc._rates()
            missing = [code for code, value in rates.items() if value is False]
            if missing:
                calc._zero_costs()
                calc.parameter_warning = _("Missing parameter(s): %s.") % ", ".join(
                    sorted(missing)
                )
                continue
            result = labor_cost(
                calc.rate_id.gross_minimum_wage,
                rates,
                worker_count=calc.worker_count,
                month_count=calc.month_count,
                employer_ss_reduction=calc.employer_ss_reduction,
                transport_monthly=calc.transport_monthly,
                clothing_yearly=calc.clothing_yearly,
                overtime_hours_monthly=calc.overtime_hours_monthly,
                overtime_coefficient=calc.overtime_coefficient,
                monthly_working_hours=calc.monthly_working_hours,
            )
            calc.employer_social_security = result["employer_social_security"]
            calc.meal = result["meal"]
            calc.clothing_monthly = result["clothing_monthly"]
            calc.overtime = result["overtime"]
            calc.total_without_profit = result["total_without_profit"]
            calc.contract_overhead = result["contract_overhead"]
            calc.minimum_unit_cost = result["minimum_unit_cost"]
            calc.minimum_hourly_cost = result["minimum_hourly_cost"]
            calc.total_minimum_cost = result["total_minimum_cost"]
