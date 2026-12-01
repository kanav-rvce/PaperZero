// Synthetic demo accounts. Passwords mirror backend/app/core/demo_accounts.py - change both together.
export interface DemoAccount { username: string; password: string; name: string; about: string }
export interface DemoGroup { role: string; accounts: DemoAccount[] }

const ADMIN = 'The administrator runs the platform: sees the dashboard, manages users, assigns reviewers to submitted questions, plans examinations and monitors security. Cannot read question text or answer keys.'
const AUTH = 'An examination authority plans examinations: sets the blueprint (how many questions per subject and difficulty), generates candidate papers and triggers the random final selection. Can also assign reviewers. Cannot read question text.'
const SETTER = 'A question setter writes exam questions with options and the correct answer, saves them as drafts and submits them for review. Sees only their own questions.'
const MULTI = 'This person has two roles, Setter and Reviewer. A drop-down at the top right switches between them. They can never review their own question.'
const REVIEWER = 'A reviewer checks questions written by others and approves, rejects or asks for changes. Sees only the questions randomly assigned to them, only while their review stage is active, and never the author\'s name.'
const AUDITOR = 'An auditor is a read-only watchdog: inspects the tamper-evident audit trail, security alerts, access logs and database statistics, and can verify that nothing was altered. Cannot read question text.'
const RELEASE = 'A release authority is one of four officials who can unlock a final paper. At least the required number (usually 3 of 4) must each approve before it can be released.'

export const DEMO_GROUPS: DemoGroup[] = [
  { role: 'Administrator', accounts: [{ username: 'admin', password: 'Admin@Orbit41', name: 'Aarav Menon', about: ADMIN }] },
  { role: 'Examination authority', accounts: [
    { username: 'auth1', password: 'Exam@Falcon27', name: 'Ishita Verma', about: AUTH },
    { username: 'auth2', password: 'Exam@Heron58', name: 'Kabir Sethi', about: AUTH }] },
  { role: 'Question setter', accounts: [
    { username: 'setter1', password: 'Setter@Maple14', name: 'Meera Iyer', about: SETTER },
    { username: 'setter2', password: 'Setter@Cedar62', name: 'Rohan Das', about: SETTER },
    { username: 'setter3', password: 'Setter@Birch39', name: 'Tanvi Joshi', about: SETTER }] },
  { role: 'Setter + Reviewer', accounts: [
    { username: 'setter4', password: 'Setter@Aspen85', name: 'Nikhil Rao', about: MULTI },
    { username: 'setter5', password: 'Setter@Willow23', name: 'Sara Qureshi', about: MULTI }] },
  { role: 'Reviewer', accounts: [
    { username: 'reviewer1', password: 'Review@Quartz71', name: 'Vikram Nair', about: REVIEWER },
    { username: 'reviewer2', password: 'Review@Topaz46', name: 'Anaya Bose', about: REVIEWER },
    { username: 'reviewer3', password: 'Review@Onyx93', name: 'Dev Malhotra', about: REVIEWER },
    { username: 'reviewer4', password: 'Review@Amber18', name: 'Pooja Kulkarni', about: REVIEWER },
    { username: 'reviewer5', password: 'Review@Coral54', name: 'Arjun Pillai', about: 'A reviewer whose account is intentionally LOCKED to demonstrate protection against repeated wrong passwords. Signing in is expected to fail.' },
    { username: 'reviewer6', password: 'Review@Jade37', name: 'Neha Chopra', about: `${REVIEWER} In the demo data this account also opened 150 questions in 10 minutes, to show how suspicious behaviour is detected.` },
    { username: 'reviewer7', password: 'Review@Opal82', name: 'Samir Khan', about: REVIEWER },
    { username: 'reviewer8', password: 'Review@Pearl65', name: 'Latika Shah', about: REVIEWER }] },
  { role: 'Auditor', accounts: [
    { username: 'auditor1', password: 'Audit@Granite29', name: 'Harini Subramanian', about: AUDITOR },
    { username: 'auditor2', password: 'Audit@Basalt76', name: 'Omar Farouk', about: AUDITOR }] },
  { role: 'Release authority', accounts: [
    { username: 'release1', password: 'Release@Comet12', name: 'Dr. Leela Krishnan', about: RELEASE },
    { username: 'release2', password: 'Release@Nova47', name: 'Dr. Ramesh Patel', about: RELEASE },
    { username: 'release3', password: 'Release@Lunar83', name: 'Dr. Farah Siddiqui', about: RELEASE },
    { username: 'release4', password: 'Release@Solar56', name: 'Dr. Joseph Mathew', about: RELEASE }] },
]
