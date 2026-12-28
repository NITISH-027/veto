"""NSE NIFTY 50 symbol list to English Wikipedia article titles.

Hand-mapped and then verified against the pageviews API: any title that returns
no data is logged and that name's attention gate stays neutral. Better an
honest gap than a wrong article.
"""
import json
import os

ARTICLE_MAP = {
    "ADANIENT": "Adani Enterprises",
    "ADANIPORTS": "Adani Ports & SEZ",
    "APOLLOHOSP": "Apollo Hospitals",
    "ASIANPAINT": "Asian Paints",
    "AXISBANK": "Axis Bank",
    "BAJAJ-AUTO": "Bajaj Auto",
    "BAJFINANCE": "Bajaj Finance",
    "BAJAJFINSV": "Bajaj Finserv",
    "BSE": "BSE Limited",
    "INDIGO": "IndiGo",
    "TMPV": "Tata Motors",
    "BEL": "Bharat Electronics",
    "BHARTIARTL": "Bharti Airtel",
    "CIPLA": "Cipla",
    "COALINDIA": "Coal India",
    "DRREDDY": "Dr. Reddy's Laboratories",
    "EICHERMOT": "Eicher Motors",
    "ETERNAL": "Zomato",
    "GRASIM": "Grasim Industries",
    "HCLTECH": "HCLTech",
    "HDFCBANK": "HDFC Bank",
    "HDFCLIFE": "HDFC Life",
    "HEROMOTOCO": "Hero MotoCorp",
    "HINDALCO": "Hindalco Industries",
    "HINDUNILVR": "Hindustan Unilever",
    "ICICIBANK": "ICICI Bank",
    "INDUSINDBK": "IndusInd Bank",
    "INFY": "Infosys",
    "ITC": "ITC Limited",
    "JIOFIN": "Jio Financial Services",
    "JSWSTEEL": "JSW Steel",
    "KOTAKBANK": "Kotak Mahindra Bank",
    "LT": "Larsen & Toubro",
    "M&M": "Mahindra & Mahindra",
    "MARUTI": "Maruti Suzuki",
    "MAXHEALTH": "Max Healthcare",
    "NESTLEIND": "Nestl\u00e9 India",
    "NTPC": "NTPC Limited",
    "ONGC": "Oil and Natural Gas Corporation",
    "POWERGRID": "Power Grid Corporation of India",
    "RELIANCE": "Reliance Industries",
    "SBILIFE": "SBI Life Insurance Company",
    "SBIN": "State Bank of India",
    "SHRIRAMFIN": "Shriram Finance",
    "SUNPHARMA": "Sun Pharma",
    "TATACONSUM": "Tata Consumer Products",
    "TATAMOTORS": "Tata Motors",
    "TATASTEEL": "Tata Steel",
    "TCS": "Tata Consultancy Services",
    "TECHM": "Tech Mahindra",
    "TITAN": "Titan Company",
    "TRENT": "Trent (company)",
    "ULTRACEMCO": "UltraTech Cement",
    "WIPRO": "Wipro",
}

# Titles that the pageviews API redirects to another article, or that resolve
# under a slightly different spelling. Kept explicit so the map stays readable.
TITLE_OVERRIDES = {
    "Adani Ports & SEZ": "Adani_Ports_and_SEZ",
    "HCLTech": "HCLTech",
    "Nestl\u00e9 India": "Nestl\u00e9_India",
    "Dr. Reddy's Laboratories": "Dr._Reddy's_Laboratories",
    "Trent (company)": "Trent_(company)",
    "Max Healthcare": "Max_Healthcare",
    "SBI Life Insurance Company": "SBI_Life_Insurance_Company",
    "Shriram Finance": "Shriram_Finance",
    "Sun Pharma": "Sun_Pharma",
}


def wiki_title(symbol: str):
    article = ARTICLE_MAP.get(symbol)
    if article is None:
        return None
    if article in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[article]
    return article.replace(" ", "_").replace("&", "%26")


def load_resolved(path="data/attention/_resolved.json"):
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    return {}


# Alternative article titles tried when the first one returns too few days.
TITLE_ALTERNATIVES = {
    "ADANIPORTS": ["Adani_Ports_and_Special_Economic_Zone", "Adani_Ports_%26_SEZ"],
    "BSE": ["Bombay_Stock_Exchange"],
    "ETERNAL": ["Eternal_Limited"],
    "TMPV": ["Tata_Motors_Passenger_Vehicles"],
    "MAXHEALTH": ["Max_Healthcare_Institute"],
    "HCLTECH": ["HCL_Technologies"],
    "INDIGO": ["InterGlobe_Aviation"],
}
