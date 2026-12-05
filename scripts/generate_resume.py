"""Generate clean PDF version of candidate resume from provided document."""

from pathlib import Path
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
OUTPUT_PDF = BASE_DIR / "data" / "Joel_Nada_Resume.pdf"
OUTPUT_PDF.parent.mkdir(parents=True, exist_ok=True)

HTML_CONTENT = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  @page {
    size: A4;
    margin: 16mm 16mm 16mm 16mm;
  }
  body {
    font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif;
    color: #222;
    line-height: 1.42;
    font-size: 10pt;
    margin: 0;
    padding: 0;
  }
  h1 {
    font-size: 21pt;
    font-weight: 700;
    margin: 0 0 3px 0;
    color: #1a365d;
  }
  .contact-info {
    font-size: 9.5pt;
    color: #4a5568;
    margin-bottom: 14px;
  }
  .contact-info a {
    color: #2b6cb0;
    text-decoration: none;
  }
  h2 {
    font-size: 12pt;
    font-weight: 700;
    color: #1a365d;
    border-bottom: 1.5px solid #cbd5e0;
    padding-bottom: 2px;
    margin-top: 13px;
    margin-bottom: 7px;
    text-transform: uppercase;
    letter-spacing: 0.5px;
  }
  p {
    margin: 0 0 5px 0;
    text-align: justify;
  }
  ul {
    margin: 0 0 7px 0;
    padding-left: 17px;
  }
  li {
    margin-bottom: 3.5px;
    text-align: justify;
  }
  .job-header {
    display: flex;
    justify-content: space-between;
    font-weight: 700;
    font-size: 10.5pt;
    color: #2d3748;
    margin-top: 6px;
  }
  .job-sub {
    display: flex;
    justify-content: space-between;
    font-style: italic;
    font-size: 9.5pt;
    color: #4a5568;
    margin-bottom: 5px;
  }
  .project-title {
    font-weight: 700;
    font-size: 10pt;
    color: #2d3748;
    margin-top: 5px;
    margin-bottom: 2px;
  }
  .project-desc {
    font-style: italic;
    font-size: 9.5pt;
    color: #4a5568;
    margin-bottom: 3px;
  }
  .skills-list {
    margin: 0;
    padding-left: 16px;
  }
  .skills-list li {
    margin-bottom: 2.5px;
  }
  b, strong {
    color: #1a202c;
  }
</style>
</head>
<body>

<h1>Joel Nada</h1>
<div class="contact-info">
  +91-7032023213 &nbsp;|&nbsp; joelnada789@gmail.com &nbsp;|&nbsp; LinkedIn Profile &nbsp;|&nbsp; Hyderabad, India
</div>

<h2>Professional Summary</h2>
<p>
Performance-driven <b>Full Stack Developer with 4 years of experience</b> designing, developing, and deploying scalable enterprise web applications using <b>React.js, JavaScript (ES6+), Java, and Spring Boot</b>. Demonstrated expertise in architecting component-based UIs, engineering resilient microservices, and integrating secure RESTful APIs. Proven track record in Agile environments at Cognizant delivering high-impact solutions for tier-1 financial and enterprise clients including American Express. Adept at state management, database query optimization, and modern CI/CD deployment pipelines.
</p>

<h2>Technical Skills</h2>
<ul class="skills-list">
  <li><b>Programming Languages:</b> Java (Java 8/11/17), JavaScript (ES6+), TypeScript, SQL, HTML5, CSS3</li>
  <li><b>Frontend Technologies:</b> React.js, Redux Toolkit, Context API, React Hooks, Next.js, Material-UI, Tailwind CSS, Responsive Web Design</li>
  <li><b>Backend &amp; Frameworks:</b> Spring Boot, Spring Framework, Spring MVC, Microservices Architecture, RESTful APIs, Spring Security, Hibernate / JPA</li>
  <li><b>Databases &amp; Persistence:</b> MySQL, PostgreSQL, MongoDB, Schema Design, Complex Query Optimization</li>
  <li><b>DevOps, Tools &amp; Methodologies:</b> Git, GitHub, Maven</li>
</ul>

<h2>Professional Work Experience</h2>
<div class="job-header">
  <span>Programmer Analyst</span>
  <span>Cognizant Technology Solutions</span>
</div>
<div class="job-sub">
  <span>Hyderabad, India</span>
  <span>August 2022 &ndash; Present</span>
</div>
<ul>
  <li><b>Full-Stack Application Development:</b> Engineered and maintained end-to-end features for enterprise web applications leveraging React.js on the frontend and Java Spring Boot microservices on the backend, accelerating feature delivery in fast-paced Agile sprints.</li>
  <li><b>Frontend Architecture &amp; State Management:</b> Architected modular, reusable UI component hierarchies using React Hooks and Redux Toolkit, reducing frontend boilerplate code by 25% and ensuring deterministic application state across complex user flows.</li>
  <li><b>RESTful API &amp; Microservices Integration:</b> Designed and consumed secure, high-throughput RESTful APIs with JSON payloads, integrating OAuth2/JWT authentication and ensuring clean contract alignment between client and server layers.</li>
  <li><b>Reporting &amp; Data Visualization:</b> Engineered interactive reporting dashboards featuring dynamic data filtering, server-side pagination, and high-performance Excel/CSV batch data ingestion pipelines.</li>
  <li><b>Responsive UI &amp; Accessibility:</b> Built accessible, pixel-perfect user interfaces adhering to WCAG standards using Material-UI and Tailwind CSS, guaranteeing seamless cross-browser and cross-device responsiveness.</li>
  <li><b>Code Quality &amp; Agile Governance:</b> Actively participated in daily stand-ups, sprint planning, backlog grooming, and technical peer reviews; championed clean code principles, test coverage with JUnit/Jest, and strict adherence to SonarQube quality gates.</li>
</ul>

<h2>Key Projects</h2>
<div class="project-title">1. Client Asset Tracker &nbsp;|&nbsp; American Express (Cognizant)</div>
<div class="project-desc">Led frontend development and backend API integration for an enterprise asset tracking web platform that automated 80% of manual asset audit workflows, significantly cutting operational reconciliation overhead within 6 months.</div>
<ul>
  <li><b>Component-Driven Architecture:</b> Engineered scalable, reusable React component libraries and multi-step form workflows with real-time schema validation, reducing user input error rates by 40%.</li>
  <li><b>Data Ingestion &amp; Extraction:</b> Built robust Excel/CSV ingestion pipelines enabling bulk data mapping directly into relational databases, paired with dynamic multi-format export capabilities (Excel and PDF).</li>
  <li><b>Lifecycle &amp; Risk Tracking:</b> Implemented stage-wise asset lifecycle tracking mechanisms with role-based access control (RBAC), receipt verification, and real-time synchronization between frontend views and backend services.</li>
  <li><b>Cross-Discipline Alignment:</b> Partnered with PMO stakeholders, solution architects, and QA engineers to translate complex audit guidelines into robust technical specifications, achieving 100% audit readiness.</li>
</ul>

<div class="project-title">2. Employee Statistics &amp; Resource Management Dashboard &nbsp;|&nbsp; Internal Enterprise Platform</div>
<div class="project-desc">Engineered a full-stack dashboard utilizing React.js and Java Spring Boot to provide executives and resource managers with real-time visual analytics into workforce allocations, headcount trends, and project staffing.</div>
<ul>
  <li><b>Full-Stack Microservices Architecture:</b> Built decoupled Spring Boot REST APIs handling complex business logic, transactional persistence, and data aggregation for workforce management.</li>
  <li><b>Database Optimization &amp; JPA:</b> Implemented Hibernate/JPA with relational database schemas, applying index tuning and pagination to process and serve large-scale employee datasets without latency lag.</li>
  <li><b>Interactive Visual Intelligence:</b> Developed interactive chart visualizations using Material-UI and modern chart libraries, allowing managers to slice and dice allocation metrics dynamically.</li>
  <li><b>Automated Testing &amp; Stability:</b> Authored unit tests using JUnit and Mockito for backend services, alongside Jest and React Testing Library for UI components, establishing high reliability and deployment stability.</li>
</ul>

<h2>Education</h2>
<div class="job-header">
  <span>Bachelor of Technology (B.Tech) in Computer Science &amp; Engineering</span>
  <span>Graduated: 2022</span>
</div>
<div class="job-sub">
  <span>Prasad V Potluri Siddhartha Institute of Technology</span>
  <span>Vijayawada, India</span>
</div>

</body>
</html>
"""

def generate_pdf():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page()
        page.set_content(HTML_CONTENT)
        page.pdf(
            path=str(OUTPUT_PDF),
            format="A4",
            print_background=True,
            margin={"top": "15mm", "bottom": "15mm", "left": "15mm", "right": "15mm"},
        )
        browser.close()
        print(f"Generated resume PDF at: {OUTPUT_PDF}")

if __name__ == "__main__":
    generate_pdf()
