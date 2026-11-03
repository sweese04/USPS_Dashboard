"""One-off: rewrote the Topics blurbs, graph questions and caveats in models/indicators.py into full sentences.

Kept for the record (it has already been applied; running it again fails its first assertion).
"""
import re
p='/mnt/c/Users/sethw/challengeX/models/indicators.py'; s=open(p).read()

def rep(old, new):
    """Replace `old`, which must occur exactly once, with `new`."""
    global s
    assert s.count(old) == 1, old
    s = s.replace(old, new)

rep('''TOPICS = {
    "Mail volume": "How much mail moves through America's households, and what kind.",
    "Correspondence": "Letters, cards and invitations people send each other.",
    "Bills & payments": "How households receive bills and choose to pay them.",
    "Advertising": "Marketing mail: how much arrives and what households do with it.",
    "Periodicals": "Magazines, newspapers and newsletters delivered by mail.",
    "Packages": "Parcels households receive through the Postal Service.",
    "Households & technology": "Internet access and online shopping, the forces reshaping mail.",
}''', '''TOPICS = {
    "Mail volume": "How much mail passes through American households each year, and what that mail is for. "
                   "These graphs are the big picture: every other topic is a closer look at one slice of these totals.",
    "Correspondence": "The personal mail people send one another, such as letters, greeting cards, invitations and announcements. "
                      "It is the most personal kind of mail and the kind most directly replaced by email, texting and social media.",
    "Bills & payments": "How households receive their bills and statements, and how they choose to pay them. "
                        "Bills and payments have long been one of First-Class Mail's largest uses, so the move to online and automatic payment matters a great deal to mail volume.",
    "Advertising": "Advertising mail: how much of it arrives, which classes of mail carry it, and what households actually do with it. "
                   "Advertising is the largest share of household mail by volume, so how people treat it shapes the whole mail stream.",
    "Periodicals": "Magazines, newspapers and newsletters that arrive by mail. "
                   "Periodicals are a small share of total mail, and they show clearly how reading habits have moved from print to screens.",
    "Packages": "Parcels that households receive through the Postal Service: how many arrive, which services carry them, and what is inside. "
                "Packages are the part of the mail that has grown, largely because of online shopping.",
    "Households & technology": "Internet access and online shopping at home. "
                               "These are not mail measures themselves, but they are the main forces behind the changes in every other topic, so they help explain the rest of the page.",
}''')

Q = {
 "How many pieces households send and receive each year, split by what the mail is for.":
 "The total number of mail pieces that American households send and receive in a year, divided into five groups by what the mail is for.",
 "Pieces of mail an average household receives in a year, by class of mail.":
 "The number of mail pieces a typical household receives in a year, broken down by the class of mail the Postal Service used to deliver it.",
 "Millions of pieces of personal correspondence households send and receive each year.":
 "The number of personal letters, greeting cards, invitations and announcements that households send and receive in a year, in millions of pieces.",
 "Share of all household bill payments made each way.":
 "Out of every bill payment households make, the percentage made by each method, such as by mail, online or by automatic bank deduction.",
 "Share of households that pay at least some bills each way (a household can use several).":
 "The percentage of households that pay at least some of their bills with each method. A household that uses several methods is counted under each one, so the lines can add up to more than 100%.",
 "Millions of bills households receive by mail each year, by who sends them.":
 "The number of bills and statements households receive by mail in a year, in millions, grouped by the kind of company or organization that sends them.",
 "Pieces of advertising an average household receives each week, by class of mail.":
 "The number of advertising pieces a typical household receives in an average week, broken down by the class of mail that carries them.",
 "Share of households by how they usually treat the advertising mail they get.":
 "The percentage of households that describe each way of handling their advertising mail, from usually reading it to usually not reading it at all.",
 "Share of advertising pieces the household says it will respond to.":
 "The percentage of advertising pieces that households said they would, or might, respond to, shown separately for Marketing Mail and First-Class Mail.",
 "Magazines, newspapers and newsletters an average household receives by mail in a year.":
 "The number of magazines, newspapers and newsletters a typical household receives by mail in a year.",
 "Postal Service packages an average household receives in a year.":
 "The number of packages a typical household receives through the Postal Service in a year.",
 "Millions of Postal Service packages households receive each year, by service.":
 "The number of packages households receive through the Postal Service in a year, in millions, broken down by the service that carried them.",
 "Millions of Postal Service packages households receive each year, by what they contain.":
 "The number of packages households receive through the Postal Service in a year, in millions, grouped by what is inside them.",
 "Share of households with internet access at home, and without it.":
 "The percentage of households that have internet access at home, and the percentage that do not.",
 "Share of households that made at least one purchase over the internet in the past month.":
 "The percentage of households that bought at least one thing online during the month before they were surveyed.",
}
for a, b in Q.items():
    rep(f'"{a}"', f'"{b}"')

rep('''        note="Transactions are bills, statements and payments; correspondence is personal, social and business letters and cards. "
             "From FY2024 the reports print this table per household instead of in billions, so the line ends at 2023.",''',
'''        note="\\"Transactions\\" means bills, statements, payments and other financial mail. \\"Correspondence\\" means personal, social "
             "and business letters and cards. Starting with the FY2024 report, this table is printed per household instead of in "
             "billions of pieces, which can't be joined to the earlier totals, so every line on this graph ends at 2023.",''')
rep('''        note="Standard Mail was renamed Marketing Mail in 2017; the two names are joined into one line.",
    ),
    # -- Correspondence''', '''        note="The Postal Service renamed Standard Mail to Marketing Mail in 2017. The rows printed under each name are joined "
             "into a single line, so the series runs unbroken across the change.",
    ),
    # -- Correspondence''')
rep('''        note="Standard Mail was renamed Marketing Mail in 2017; the two names are joined into one line.",
    ),
    Indicator(
        "advertising-treatment"''', '''        note="The Postal Service renamed Standard Mail to Marketing Mail in 2017. The rows printed under each name are joined "
             "into a single line. \\"Unaddressed\\" mail is advertising delivered to every address on a route without a name on it.",
    ),
    Indicator(
        "advertising-treatment"''')
rep('''note="The 2002 and 2003 editions printed these shares without a % sign; they are the same measure.",''',
    '''note="The 2002 and 2003 reports printed these shares without a percent sign. They measure the same thing as every other "
             "year, so they are included on the same line. The Postal Service renamed Standard Mail to Marketing Mail in 2017, and "
             "both names are joined into one line.",''')
rep('''        note="USPS renamed and regrouped its ground products several times (Package Services, Parcel Select, Ground Advantage), "
             "so ground packages aren't shown on their own; they're included in all packages.",''',
'''        note="The Postal Service renamed and regrouped its ground shipping products several times over the years (Package "
             "Services, Parcel Select and now Ground Advantage). Because those names never line up into one consistent series, ground "
             "packages are not drawn as a line of their own, but they are counted in the \\"All packages\\" line.",''')
rep('''        note="Later editions renamed some categories; \\"health & medicine\\" was pharmaceuticals and contacts before it was widened.",''',
'''        note="Later reports renamed some of these categories. In particular, \\"Health & medicine\\" was printed as pharmaceuticals and "
             "contact lenses before the category was widened to cover all health, medical, dental and vision products, so part of "
             "its rise comes from the wider definition.",''')
rep('''        note="Worked out as 100% minus the printed share of households that made no online purchases. "
             "Editions after FY2018 changed this table's layout (the year moved into each column name) and its later "
             "values don't read back consistently, so the series stops at 2018.",''',
'''        note="The reports print the share of households that made no online purchases, so this line is worked out as 100% "
             "minus that figure. Reports after FY2018 changed the layout of this table (the year moved into each column name), and "
             "the later values can't be read back consistently, so the line stops at 2018 rather than risk showing wrong numbers.",''')
open(p,'w').write(s)
