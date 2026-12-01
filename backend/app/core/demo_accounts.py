"""Passwords of the synthetic demo accounts (one per account). Development / demonstration only.
The Login page keeps the same list in frontend/src/content/demoAccounts.ts."""

DEMO_PASSWORDS = {
    "admin": "Admin@Orbit41",
    "auth1": "Exam@Falcon27", "auth2": "Exam@Heron58",
    "setter1": "Setter@Maple14", "setter2": "Setter@Cedar62", "setter3": "Setter@Birch39", "setter4": "Setter@Aspen85", "setter5": "Setter@Willow23",
    "reviewer1": "Review@Quartz71", "reviewer2": "Review@Topaz46", "reviewer3": "Review@Onyx93", "reviewer4": "Review@Amber18",
    "reviewer5": "Review@Coral54", "reviewer6": "Review@Jade37", "reviewer7": "Review@Opal82", "reviewer8": "Review@Pearl65",
    "auditor1": "Audit@Granite29", "auditor2": "Audit@Basalt76",
    "release1": "Release@Comet12", "release2": "Release@Nova47", "release3": "Release@Lunar83", "release4": "Release@Solar56",
}


def demo_password(username: str) -> str:
    return DEMO_PASSWORDS[username]
