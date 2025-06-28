from yfinance_data.equities import EquityTicker


class FundamentalAnalysis:
    def __init__(self, ticker: EquityTicker):
        self.ticker = ticker

    def get_value(self, df, key, year=0):
        try:
            return df.iloc[:, year].get(key, 0)
        except Exception as e:
            raise ValueError(
                f"Error retrieving value for {key} in year {year}: {e}"
            ) from e

    # 1
    def _return_on_assets(self, year=0) -> float:
        income_statement = self.ticker.get_income_statement()
        if income_statement is None or len(income_statement) == 0:
            return 0.0

        net_income = float(self.get_value(income_statement, "Net Income", year)) or 0.0
        balance_sheet = self.ticker.get_balance_sheet()
        if balance_sheet is None or len(balance_sheet) == 0:
            return 0.0

        total_assets = float(self.get_value(balance_sheet, "Total Assets", year)) or 0.0

        r_o_a = net_income / total_assets if total_assets != 0 else 0.0
        return int(r_o_a > 0.0)  # Return 1 if positive, else 0

    # 2
    def _operating_cash_flow(self) -> float:
        cash_flow_statement = self.ticker.get_cash_flow()
        if cash_flow_statement is None or len(cash_flow_statement) == 0:
            return 0.0

        operating_cash_flow = (
            float(self.get_value(cash_flow_statement, "Operating Cash Flow")) or 0.0
        )

        return int(operating_cash_flow > 0)

    # 3
    def _change_in_roa(self) -> float:
        roa_current = self._return_on_assets()
        roa_previous = self._return_on_assets(year=1)
        return int(roa_current > roa_previous)

    # 4
    def _accruals(self) -> float:
        roa = self._return_on_assets()
        total_assets = self._return_on_assets()
        operating_cash_flow = self._operating_cash_flow()
        accruals = (
            (operating_cash_flow / total_assets) - roa if total_assets != 0 else 0
        )

        return int(accruals > 0)

    # 5
    def _decrease_in_long_term_debt_ratio(self) -> float:
        balance_sheet = self.ticker.get_balance_sheet()
        if balance_sheet is None or len(balance_sheet) == 0:
            return 0.0

        long_term_debt_current = (
            float(self.get_value(balance_sheet, "Long Term Debt")) or 0.0
        )
        long_term_debt_previous = float(
            self.get_value(balance_sheet, "Long Term Debt", year=1) or 0.0
        )

        total_assets = (
            float(self.get_value(balance_sheet, "Total Assets", year=0)) or 0.0
        )
        total_assets_prev = (
            float(self.get_value(balance_sheet, "Total Assets", year=1)) or 0.0
        )

        debt_ratio = long_term_debt_current / total_assets if total_assets != 0 else 0
        debt_ratio_prev = (
            long_term_debt_previous / total_assets_prev if total_assets_prev != 0 else 0
        )

        return int(debt_ratio < debt_ratio_prev)

    # 6
    def _increase_in_current_ratio(self) -> float:
        balance_sheet = self.ticker.get_balance_sheet()

        current_assets = (
            float(self.get_value(balance_sheet, "Total Current Assets")) or 0.0
        )
        current_liabilities = (
            float(self.get_value(balance_sheet, "Total Current Liabilities")) or 0.0
        )
        current_ratio = (
            current_assets / current_liabilities if current_liabilities != 0 else 0
        )

        current_liabilities_prev = (
            float(self.get_value(balance_sheet, "Total Current Liabilities", 1)) or 0.0
        )
        current_assets_prev = (
            float(self.get_value(balance_sheet, "Total Current Assets", 1)) or 0.0
        )
        current_ratio_prev = (
            current_assets_prev / current_liabilities_prev
            if current_liabilities_prev != 0
            else 0
        )

        return int(current_ratio > current_ratio_prev)

    # 7
    def _no_new_equity_issued(self) -> float:
        balance_sheet = self.ticker.get_balance_sheet()
        common_stock = self.get_value(balance_sheet, "Common Stock") or 0.0
        common_stock_prev = self.get_value(balance_sheet, "Common Stock", 1) or 0.0
        # Fallback to Total Stockholder Equity if Common Stock is unavailable
        if common_stock == 0 or common_stock_prev == 0:
            common_stock = (
                self.get_value(balance_sheet, "Total Stockholder Equity") or 0.0
            )
            common_stock_prev = (
                self.get_value(balance_sheet, "Total Stockholder Equity", 1) or 0.0
            )
        equity_issuance = (
            common_stock <= common_stock_prev * 1.05 if common_stock_prev != 0 else True
        )

        return int(equity_issuance)

    # 8
    def _increase_in_gross_margin(self) -> float:
        income_statement = self.ticker.get_income_statement()

        gross_profit = self.get_value(income_statement, "Gross Profit") or 0.0
        revenue = self.get_value(income_statement, "Total Revenue") or 0.0
        gross_margin = gross_profit / revenue if revenue != 0 else 0

        gross_profit_prev = self.get_value(income_statement, "Gross Profit", 1) or 0.0
        revenue_prev = self.get_value(income_statement, "Total Revenue", 1) or 0.0
        gross_margin_prev = gross_profit_prev / revenue_prev if revenue_prev != 0 else 0

        return int(gross_margin > gross_margin_prev)

    # 9
    def _increase_in_asset_turnover(self) -> float:
        income_statement = self.ticker.get_income_statement()
        balance_sheet = self.ticker.get_balance_sheet()
        revenue = self.get_value(income_statement, "Total Revenue") or 0.0
        total_assets = (
            float(self.get_value(balance_sheet, "Total Assets", year=0)) or 0.0
        )
        revenue_prev = self.get_value(income_statement, "Total Revenue", 1) or 0.0
        total_assets_prev = (
            float(self.get_value(balance_sheet, "Total Assets", year=1)) or 0.0
        )

        asset_turnover = revenue / total_assets if total_assets != 0 else 0
        asset_turnover_prev = (
            revenue_prev / total_assets_prev if total_assets_prev != 0 else 0
        )
        return int(asset_turnover > asset_turnover_prev)

    def piotroski_f1_score(self) -> int:
        """
        Calculate the Piotroski F-Score for the ticker.
        The F-Score is a score between 0 and 9 based on the financial health of the company.
        """
        # Check if the ticker has valid historical data
        if self.ticker.get_latest_year() is None:
            return 0.0

        profitability_score = 0
        profitability_score += self._return_on_assets()
        profitability_score += self._operating_cash_flow()
        profitability_score += self._change_in_roa()
        profitability_score += self._accruals()

        leverage_score = 0
        leverage_score += self._decrease_in_long_term_debt_ratio()
        leverage_score += self._increase_in_current_ratio()
        leverage_score += self._no_new_equity_issued()

        efficiency_score = 0
        efficiency_score += self._increase_in_gross_margin()
        efficiency_score += self._increase_in_asset_turnover()

        # weights for each score
        f1 = (
            (profitability_score / 4) * 0.5
            + (leverage_score / 3) * 0.3
            + (efficiency_score / 2) * 0.2
        ) * 100

        return float(f1)
