import csv
import io
from datetime import date
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.analytics.risk import compute_portfolio_risk_analytics
from app.health.scorer import compute_portfolio_health
from app.portfolio.engine import compute_portfolio_valuation
from app.portfolio.service import list_transactions


def generate_report_csv(
    portfolio_id: int,
    user_id: int,
    report_type: str = "summary",
    as_of_date: date | None = None,
) -> tuple[str, str]:
    """Generate CSV report text and suggested filename for summary/performance/transactions/risk/health."""
    report_type = report_type.lower()
    valuation = compute_portfolio_valuation(portfolio_id, user_id, as_of_date=as_of_date)
    buf = io.StringIO()
    writer = csv.writer(buf)

    if report_type == "transactions":
        txs = list_transactions(portfolio_id, user_id)
        writer.writerow(
            [
                "ID", "Date", "Scheme Code", "Scheme Name", "Category",
                "Type", "NAV", "Units", "Amount", "Charges", "Notes",
            ]
        )
        for t in reversed(txs):
            writer.writerow(
                [
                    t["id"], t["transaction_date"].isoformat(), t["scheme_code"],
                    t["scheme_name"], t["scheme_category"] or "", t["transaction_type"],
                    str(t["nav"]), str(t["units"]), str(t["amount"]),
                    str(t["charges"]), t["notes"] or "",
                ]
            )
    elif report_type == "performance":
        writer.writerow(
            [
                "Scheme Code", "Scheme Name", "AMC", "Category", "Plan", "Units Held",
                "Avg Cost/Unit", "Cost Basis", "Current NAV", "NAV Date", "Status",
                "Current Value", "Unrealized PnL", "Realized PnL", "Abs Return %",
                "CAGR %", "XIRR %", "Allocation %",
            ]
        )
        for h in valuation["holdings"]:
            writer.writerow(
                [
                    h["scheme_code"], h["scheme_name"], h["amc"], h["scheme_category"] or "",
                    h["plan"] or "", h["units_held"], h["average_cost_per_unit"] or "",
                    h["cost_basis_remaining"], h["current_nav"] or "", h["nav_date"] or "",
                    h["valuation_status"], h["current_value"] if h["current_value"] is not None else "",
                    h["unrealized_pnl"] if h["unrealized_pnl"] is not None else "",
                    h["realized_pnl"], h["absolute_return_pct"] if h["absolute_return_pct"] is not None else "",
                    h["cagr_pct"] if h["cagr_pct"] is not None else "",
                    h["xirr_pct"] if h["xirr_pct"] is not None else "",
                    h["allocation_pct"],
                ]
            )
    elif report_type == "risk":
        risk = compute_portfolio_risk_analytics(portfolio_id, user_id, as_of_date=as_of_date)
        vol = risk.get("volatility_and_sharpe", {})
        dd = risk.get("drawdown") or {}
        conc = risk.get("concentration", {})
        bm = risk.get("benchmark_comparison", {})
        writer.writerow(["Metric", "Value"])
        writer.writerow(["As Of Date", risk["as_of_date"]])
        writer.writerow(["Sufficient Return Data", risk["has_sufficient_data"]])
        writer.writerow(["Observations", vol.get("observations", 0)])
        writer.writerow(["Annualized Volatility (%)", vol.get("annualized_volatility_pct")])
        writer.writerow(["Sharpe Ratio", vol.get("sharpe_ratio")])
        writer.writerow(["Max Drawdown (%)", dd.get("max_drawdown_pct")])
        writer.writerow(["HHI Index", conc.get("hhi_index")])
        writer.writerow(["Effective Number of Funds", conc.get("effective_number_of_funds")])
        writer.writerow(["Top 1 Scheme (%)", conc.get("top_1_scheme_pct")])
        writer.writerow(["Benchmark Return (%)", bm.get("benchmark_return_pct")])
        writer.writerow(["Portfolio TWR Return (%)", bm.get("portfolio_twr_return_pct")])
        writer.writerow(["Beta", bm.get("beta")])
    elif report_type == "health":
        health = compute_portfolio_health(portfolio_id, user_id, as_of_date=as_of_date)
        writer.writerow(["Portfolio", valuation["portfolio"]["name"]])
        writer.writerow(["Overall Score", health.get("overall_score")])
        writer.writerow(["Grade", health.get("grade")])
        writer.writerow(["Health Label", health.get("health_label")])
        writer.writerow(["Risk Classification", health.get("risk_classification")])
        writer.writerow([])
        writer.writerow(["Factor", "Score", "Max Score", "Status", "Explanation"])
        for f in health.get("factor_breakdown", []):
            writer.writerow([f["factor"], f["score"], f["max_score"], f["status"], f["explanation"]])
    else:
        writer.writerow(["Metric", "Value"])
        writer.writerow(["Portfolio Name", valuation["portfolio"]["name"]])
        writer.writerow(["As Of Date", valuation["as_of_date"]])
        writer.writerow(["Total Invested (Gross)", valuation["total_invested_gross"]])
        writer.writerow(["Remaining Cost Basis", valuation["cost_basis_remaining"]])
        writer.writerow(["Current Market Value", valuation["current_market_value"]])
        writer.writerow(["Unrealized PnL", valuation["unrealized_pnl"]])
        writer.writerow(["Realized PnL", valuation["realized_pnl"]])
        writer.writerow(["Total Dividends", valuation["total_dividends"]])
        writer.writerow(["Absolute Return (%)", valuation["absolute_return_pct"]])
        writer.writerow(["CAGR (%)", valuation["cagr_pct"]])
        writer.writerow(["XIRR (%)", valuation["xirr_pct"]])
        writer.writerow(["Active Holdings", valuation["holdings_count"]])

    filename = f"portfolio_{portfolio_id}_{report_type}_report.csv"
    return buf.getvalue(), filename


def generate_report_pdf(
    portfolio_id: int,
    user_id: int,
    as_of_date: date | None = None,
) -> tuple[bytes, str]:
    """Generate a comprehensive multi-section PDF portfolio health & analytics report."""
    valuation = compute_portfolio_valuation(portfolio_id, user_id, as_of_date=as_of_date)
    risk = compute_portfolio_risk_analytics(portfolio_id, user_id, as_of_date=as_of_date)
    health = compute_portfolio_health(portfolio_id, user_id, as_of_date=as_of_date)
    txs = list_transactions(portfolio_id, user_id)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=32, rightMargin=32, topMargin=32, bottomMargin=32)
    styles = getSampleStyleSheet()
    elements = []

    def make_table(data, col_widths=None):
        t = Table(data, colWidths=col_widths, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("PADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        return t

    elements.append(Paragraph(f"Portfolio Health & Analytics Report: {valuation['portfolio']['name']}", styles["Title"]))
    elements.append(Paragraph(f"Valuation Date: {valuation['as_of_date']} | Policy: FIFO + Carry-Forward NAV", styles["Normal"]))
    elements.append(Spacer(1, 12))

    # 1. Summary
    elements.append(Paragraph("1. Portfolio Summary", styles["Heading2"]))
    summary_rows = [
        ["Metric", "Value", "Metric", "Value"],
        [
            "Gross Invested", f"INR {valuation['total_invested_gross']:,.2f}",
            "Current Value", f"INR {valuation['current_market_value']:,.2f}" if valuation["current_market_value"] is not None else "Incomplete",
        ],
        [
            "Remaining Cost", f"INR {valuation['cost_basis_remaining']:,.2f}",
            "Unrealized P&L", f"INR {valuation['unrealized_pnl']:,.2f}" if valuation["unrealized_pnl"] is not None else "Incomplete",
        ],
        [
            "Realized P&L", f"INR {valuation['realized_pnl']:,.2f}",
            "XIRR / CAGR", f"{valuation['xirr_pct']}% / {valuation['cagr_pct']}%",
        ],
    ]
    elements.append(make_table(summary_rows, col_widths=[115, 145, 115, 145]))
    elements.append(Spacer(1, 12))

    # 2. Holdings
    elements.append(Paragraph("2. Fund-wise Performance", styles["Heading2"]))
    if valuation["holdings"]:
        h_rows = [["Scheme", "Units", "Cost", "Value", "XIRR %", "Alloc %"]]
        for h in valuation["holdings"][:20]:
            h_rows.append(
                [
                    Paragraph(h["scheme_name"][:45], styles["Normal"]),
                    f"{h['units_held']:.3f}",
                    f"{h['cost_basis_remaining']:,.2f}",
                    f"{h['current_value']:,.2f}" if h["current_value"] is not None else h["valuation_status"],
                    f"{h['xirr_pct']}%" if h["xirr_pct"] is not None else "N/A",
                    f"{h['allocation_pct']}%",
                ]
            )
        elements.append(make_table(h_rows, col_widths=[190, 60, 75, 75, 60, 60]))
    else:
        elements.append(Paragraph("No holdings recorded.", styles["Normal"]))
    elements.append(Spacer(1, 12))

    # 3. Risk & Health
    elements.append(Paragraph("3. Risk Analytics & Health Score", styles["Heading2"]))
    vol = risk.get("volatility_and_sharpe", {})
    dd = risk.get("drawdown") or {}
    elements.append(
        Paragraph(
            f"Health Score: <b>{health.get('overall_score')}/100</b> (Grade {health.get('grade')} - {health.get('health_label')}) | "
            f"Risk Classification: <b>{health.get('risk_classification')}</b>",
            styles["Normal"],
        )
    )
    elements.append(
        Paragraph(
            f"Annualized Volatility: {vol.get('annualized_volatility_pct')}% | Sharpe Ratio: {vol.get('sharpe_ratio')} | "
            f"Max Drawdown: {dd.get('max_drawdown_pct')}% | HHI: {risk.get('concentration', {}).get('hhi_index')}",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 8))

    if health.get("factor_breakdown"):
        f_rows = [["Factor", "Score", "Status", "Explanation"]]
        for f in health["factor_breakdown"]:
            f_rows.append(
                [
                    f["factor"],
                    f"{f['score']}/{f['max_score']}",
                    f["status"],
                    Paragraph(f["explanation"], styles["Normal"]),
                ]
            )
        elements.append(make_table(f_rows, col_widths=[140, 55, 95, 230]))
    elements.append(Spacer(1, 12))

    # 4. Recent Transactions
    elements.append(Paragraph("4. Transaction History (Latest 25)", styles["Heading2"]))
    if txs:
        t_rows = [["Date", "Type", "Scheme", "NAV", "Units", "Amount"]]
        for t in txs[:25]:
            t_rows.append(
                [
                    t["transaction_date"].isoformat(),
                    t["transaction_type"],
                    Paragraph(t["scheme_name"][:40], styles["Normal"]),
                    str(t["nav"]),
                    str(t["units"]),
                    f"{float(t['amount']):,.2f}",
                ]
            )
        elements.append(make_table(t_rows, col_widths=[65, 70, 195, 55, 65, 70]))
    else:
        elements.append(Paragraph("No transactions recorded.", styles["Normal"]))

    elements.append(Spacer(1, 14))
    elements.append(Paragraph(f"<i>{health.get('disclaimer', '')}</i>", styles["Normal"]))

    doc.build(elements)
    return buffer.getvalue(), f"portfolio_{portfolio_id}_full_report.pdf"
