from yfinance_data.equities import EquityTicker


class FundamentalAnalysis:
    def __init__(self, ticker: EquityTicker):
        self.ticker = ticker

    def get_value(self, df, key, year=0):
        try:
            return df.iloc[:, year].get(key, 0)
        except Exception as e:
            print(f"Error retrieving value for {key} in year {year}: {e}")
            return 0

    def _return_on_assets(self, year=0) -> float:
        income_statement = self.ticker.get_income_statement()
        if income_statement is None or len(income_statement) == 0:
            return 0.0

        net_income = 0.0
        if "Net Income" in income_statement.index:
            net_income = float(self.get_value(income_statement, "Net Income", year))

        total_assets = 0.0
        balance_sheet = self.ticker.get_balance_sheet()
        if balance_sheet is None or len(balance_sheet) == 0:
            return 0.0

        if "Total Assets" in balance_sheet.index:
            total_assets = float(self.get_value(balance_sheet, "Total Assets", year))

        return net_income / total_assets if total_assets != 0 else 0.0

    def _operating_cash_flow(self) -> float:
        cash_flow_statement = self.ticker.get_cash_flow()
        if cash_flow_statement is None or len(cash_flow_statement) == 0:
            return 0.0

        operating_cash_flow = 0.0
        if "Operating Cash Flow" in cash_flow_statement.index:
            operating_cash_flow = float(
                self.get_value(cash_flow_statement, "Operating Cash Flow")
            )

        return operating_cash_flow

    def _change_in_roa(self) -> float:
        roa_current = self._return_on_assets()
        roa_previous = self._return_on_assets(year=1)
        return int(roa_current > roa_previous)
