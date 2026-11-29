#!/usr/bin/env node
/**
 * resume/compiler/buildKarateApiResume.js
 *
 * Generates a custom CARL-format resume (.docx and .md) for Thomas S. Snyder
 * tailored to: Software Engineer - Karate API (Remote).
 *
 * Usage:
 *   node compiler/buildKarateApiResume.js
 */

import { writeFileSync, mkdirSync, existsSync } from 'fs';
import { resolve, dirname } from 'path';
import { fileURLToPath } from 'url';
import {
  Document,
  Packer,
  Paragraph,
  TextRun,
  HeadingLevel,
  AlignmentType,
  BorderStyle,
  ShadingType,
  TabStopType,
} from 'docx';

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);
const PROJECT_ROOT = resolve(__dirname, '..', '..');
const OUT_DIR = resolve(PROJECT_ROOT, 'tailored_outputs', 'Software_Engineer_Karate_API');

const RESUME = {
  basics: {
    name: 'Thomas S. Snyder',
    headline: 'Software Engineer | Karate API Automation, CI/CD & Agentic AI Workflows',
    location: 'Redmond, WA (Remote)',
    email: 'Mr.Thomas.Snyder@gmail.com',
    linkedin: 'linkedin.com/in/mr-thomas-snyder',
    githubHarness: 'github.com/Saikojin/seikoclaw-harness',
    githubProfile: 'github.com/Mr-Thomas-Snyder',
    summary:
      'Software Engineer and Principal Quality Architect with 26+ years of experience across Smartsheet, OpenMarket, Microsoft, NVIDIA, and enterprise SaaS teams. Built Karate API and end-to-end automation suites from zero baseline to 1,500+ tests covering 85% of manual regression, authored reusable Karate templates and containerized CI/CD runners, and engineered multi-model agentic development workflows across Anthropic (Claude), xAI (Grok), OpenAI (GPT/Codex), and Google (Gemini) models. Combines hands-on Java, JavaScript/TypeScript, and Python engineering with deterministic deployment verification gates, flaky-test reduction, secure secrets management, and clear developer documentation.',
  },

  skillGroups: [
    {
      category: 'Karate & API Automation',
      items:
        'Karate DSL (1.4+), Gherkin/BDD, REST APIs, JSON, HTTP, SOAP APIs, API Authentication, Standalone Karate Mock Servers, Parallel Test Execution, JUnit 5, Playwright, Postman, Fit/FitNesse, BrowserStack',
    },
    {
      category: 'Agentic AI & Multi-Model Workflows',
      items:
        'Anthropic (Claude), xAI (Grok), OpenAI (GPT/Codex), Google (Gemini), Local GGUF/llama.cpp, AI-Generated API Test Scenarios, Multi-Agent Orchestration, Model Context Protocol (MCP), Automated PR & Review Workflows, Deterministic Quality Gates, Skill Routing Evals',
    },
    {
      category: 'Languages & Build Tooling',
      items:
        'Java (11/17), JavaScript, TypeScript, Python, Node.js, Bash, PowerShell, Maven, FastAPI, Vitest, Pytest, SQL',
    },
    {
      category: 'CI/CD, Containers & Cloud',
      items:
        'Docker, Docker Compose, Kubernetes, Helm, Jenkins (Jenkinsfile), GitHub Actions, TeamCity, AWS, Terraform, Git Branching/PR/Code Review Workflows, Pipeline-Based Deployment Gates',
    },
    {
      category: 'Reliability, Security & Enablement',
      items:
        'Flaky-Test Elimination, Deterministic State Resets, Test Coverage Analysis, AES-GCM Secrets Vaults, CI Environment Variables & Secrets Hygiene, Splunk, Grafana, WinDbg, Onboarding Runbooks & Reusable Templates',
    },
  ],

  experience: [
    {
      company: 'SeikoClaw / Independent Agentic AI & Karate R&D',
      position: 'Principal Agentic Systems & Test Automation Engineer',
      location: 'Redmond, WA / Remote',
      dates: '2025/12 to Present',
      summary:
        'Architected production multi-agent software engineering workflows, AI-assisted test generation pipelines, and modernized Karate 1.4 automation frameworks across web, API, and mobile targets.',
      carlBullets: [
        {
          context:
            'AI-generated code and tests across complex repositories frequently drifted across long sessions, skipped edge cases, or passed mock-only checks without real runtime proof.',
          action:
            'Built SeikoClaw-Harness in Python and TypeScript across Anthropic (Claude), xAI (Grok), OpenAI (GPT/Codex), and Google (Gemini) models. Combined 130+ modular skills and declarative task-graph playbooks with isolated Git sandbox branches, automated API and spec behavior inventory, AI-assisted test generation, PR evidence templates, and deterministic verification gates.',
          result:
            'Achieved 100% defect containment across 12 engineering and QA dimensions in controlled A/B benchmarking (ClawExerMart vs. RawExerMart) and automated end-to-end test validation and branch merge gating.',
          learning:
            'Separating AI test and code generation from isolated adversarial verification and hard runtime receipts turns multi-model agentic workflows into dependable engineering gates.',
        },
        {
          context:
            'Full-stack web and API applications needed fast, deterministic Karate test suites capable of running cleanly in local development and containerized CI/CD without flaky sleeps or external environment coupling.',
          action:
            'Engineered modernized Karate 1.4, Java 11/17, JUnit 5, and Maven frameworks (qa-base and Karate_adberrain) with tagged REST API, backend logic, WebGL UI, and E2E Rabbit Path suites, standalone Karate mock servers, Clean Slate state-reset scripts, waitUntil polling helpers, Docker Compose browser services, and a Dockerized Jenkins pipeline (maven:3.8-eclipse-temurin-11).',
          result:
            'Eliminated brittle WebDriver coupling and cross-test state leakage, and enabled one-command tag-filtered CI runs (@smoke, @api, @rabbit) with archived Karate HTML and Cucumber JSON reports.',
          learning:
            'Combining Karate mock services with deterministic state resets and event-based polling removes the root causes of pipeline flakiness.',
        },
        {
          context:
            'Autonomous CI workflows and local multi-model tools handled sensitive credentials, rate-limited endpoints, and third-party site changes that caused silent failures.',
          action:
            'Implemented an AES-GCM encrypted secrets vault (openbrain/vault.py), GitHub Actions scheduled workflows using masked Secrets-only PII hygiene and idempotent bootstrap scripts, plus TalentScout Playwright automation with HTTP 429 circuit breakers and DOM selector drift self-healing.',
          result:
            'Delivered zero-leak public-repo CI pipelines running three times daily with automated delta packaging, resilient fault recovery, and 38/38 passing Vitest compiler specs.',
          learning:
            'Enforcing secrets hygiene and bounded circuit breakers at system boundaries prevents both credential exposure and cascading CI failures.',
        },
        {
          context:
            'Appium-based mobile test runs introduced heavy server overhead, slow feedback loops, and flaky Jetpack Compose locator failures.',
          action:
            'Built a Karate DSL Pure-ADB Android harness (karate_androidnow) in Java using uiautomator XML bounds parsing with Jsoup, logcat event synchronization, pre-test pm clear resets, and embedded Karate report screenshots.',
          result:
            'Cut mobile E2E execution time by ~50% compared to Appium 2 while maintaining a 100% green build across 7 core user flows with zero Appium or Selenium Grid dependencies.',
          learning:
            'Using direct protocol layers and event-driven synchronization inside Karate runners produces faster, more reliable automated suites than heavy middleware stacks.',
        },
      ],
      techStack:
        'Karate 1.4, Java 11/17, Maven, JUnit 5, Python, TypeScript, Node.js, Anthropic Claude, xAI Grok, OpenAI GPT/Codex, Google Gemini, MCP, Docker, Jenkins, GitHub Actions, Playwright, SQLite, ChromaDB, AES-GCM Vault',
    },
    {
      company: 'Smartsheet',
      position: 'Senior QA Engineer',
      location: 'Bellevue, WA / Remote',
      dates: '2021/11 to 2025/12',
      summary:
        'Led Karate test automation architecture and execution for a Drupal web platform and custom enterprise applications, scaling coverage from zero to org-wide adoption.',
      carlBullets: [
        {
          context:
            'Release cycles relied entirely on manual testing with zero automated regression coverage, creating bottlenecks before deployments and leaving no bandwidth for deeper exploratory testing.',
          action:
            'Designed and built a Karate DSL automation suite from scratch using JavaScript, IntelliJ, and custom parallel execution and wait-timing configurations, expanding from API validation into full-flow UI, visual comparison, and performance checks.',
          result:
            'Scaled the suite from 0 to 1,500+ automated tests across 85% of manual test scope, and freed QA and engineering teams to shift effort toward exploratory testing.',
          learning:
            'Tuning parallel execution and explicit wait timings early keeps large Karate suites stable and trusted as test volume crosses four figures.',
        },
        {
          context:
            'Engineering and product stakeholders lacked consistent visibility into automated test coverage, defect triage status, and cross-browser release readiness.',
          action:
            'Maintained and expanded automated execution reporting, managed BrowserStack cross-browser and mobile validation runs, and drove end-to-end defect triage and lifecycle tracking in Jira and Confluence.',
          result:
            'Delivered clear, repeatable release-readiness metrics to stakeholders and accelerated bug reproduction and resolution across web and mobile targets.',
          learning:
            'Transparent reporting and measurable coverage gains convert skeptical peers into active supporters of test automation.',
        },
        {
          context:
            'Entrenched manual-testing habits and undocumented system behaviors slowed automation adoption across peer QA engineers.',
          action:
            'Audited undocumented product flows, published practical documentation and examples in Confluence, and championed repeatable Karate patterns across the team.',
          result:
            'Closed hidden specification gaps and established shared automation practices that enabled developers and PMs to rely on automated checks.',
          learning:
            'Proactively auditing documentation gaps and pairing clear examples with automation lowers adoption friction faster than mandates alone.',
        },
      ],
      techStack:
        'Karate DSL, JavaScript, REST APIs, BrowserStack, Drupal, IntelliJ, Git, Jira, Confluence',
    },
    {
      company: 'OpenMarket',
      position: 'Senior QA Engineer',
      location: 'Seattle, WA / Remote',
      dates: '2019/01 to 2021/06',
      summary:
        'Engineered Karate API automation and cloud-migration test standards for high-throughput SMS, MMS, and RCS messaging web services.',
      carlBullets: [
        {
          context:
            'Multiple engineering teams migrating SMS, MMS, and RCS services to AWS lacked a standardized way to validate API contracts and regression behavior across refactored services.',
          action:
            'Built data-driven Karate API test suites and designed a reusable Karate API test template distributed to cloud-migration teams, integrating execution with GitHub, Docker, AWS, Terraform, and CI/CD controls.',
          result:
            'Accelerated new test-suite setup company-wide, established consistent API validation across cloud services, and standardized Git and CI/CD workflows across QA.',
          learning:
            'Providing teams with a turnkey, reusable Karate project template multiplies engineering velocity far more than writing isolated tests for one service.',
        },
        {
          context:
            'Legacy Fit/FitNesse automation and core messaging services had minimal documentation, slowing engineer onboarding and causing frequent merge conflicts.',
          action:
            'Reverse-engineered undocumented service behaviors, maintained Fit/FitNesse suites alongside new Karate tests, resolved repository merge conflicts, and built centralized documentation stores for test tools and methods.',
          result:
            'Became a product subject-matter expert, standardized QA practices across the organization, and reduced ramp-up friction for developers and QA engineers.',
          learning:
            'Treating onboarding documentation and runnable examples as first-class engineering deliverables exposes hidden API defects early.',
        },
      ],
      techStack:
        'Karate DSL, REST APIs, Fit/FitNesse, AWS, Docker, Kubernetes, Helm, Terraform, Postman, GitHub, Bash, IntelliJ, TeamCity',
    },
    {
      company: 'Apptio',
      position: 'Senior QA Engineer',
      location: 'Bellevue, WA',
      dates: '2018/04 to 2018/12',
      summary:
        'Principal QA engineer validating Fortune 500 enterprise SaaS upgrades, client environment deployments, and custom data-migration pipelines.',
      carlBullets: [
        {
          context:
            'Fortune 500 upgrade validations ran across client-specific database schemas and undocumented custom migration scripts, stretching regression passes beyond a full business day.',
          action:
            'Deployed and configured isolated client upgrade instances, debugged bespoke data-migration scripts with developers and SDETs, and authored structured operational cheat sheets and knowledge-base guides.',
          result:
            'Cut manual regression test cycles by 50% (full day to half day), caught logic defects in development migration scripts prior to client rollout, and enabled single-day upgrade certification.',
          learning:
            'Standardizing repeatable validation checklists and debugging environment scripts directly at the data layer prevents late-stage upgrade failures.',
        },
      ],
      techStack:
        'Enterprise Web Apps, Data Migration Scripts, Zephyr, SQL, Windows, Knowledge Base Runbooks',
    },
    {
      company: 'Placed Inc.',
      position: 'Software Test Engineer',
      location: 'Seattle, WA',
      dates: '2015/11 to 2018/01',
      summary:
        'Founding QA engineer establishing CI/CD test triggers, backend data-pipeline validation, and multi-platform release processes across web, iOS, and Android.',
      carlBullets: [
        {
          context:
            'Aggressive daily web releases, quarterly mobile app-store launches, and continuous backend data-ingestion pipelines operated without synchronized QA gates or standardized processes.',
          action:
            'Configured Jenkins CI/CD triggers aligning mobile app builds with web and data deployments, introduced Man-in-the-Middle (MitM) proxy testing for negative and security scenarios, and authored QA baseline guidelines and onboarding handbooks.',
          result:
            'Scaled the QA function from a single tester to a structured team (lead, SDET, manual testers) with repeatable CI-aligned coverage across web, mobile, and analytics data pipelines.',
          learning:
            'Understanding the underlying build pipeline and network traffic via proxies is essential before codifying sustainable release quality gates.',
        },
      ],
      techStack:
        'Jenkins CI/CD, MitM Proxies, BrowserStack, Optimizely, Android SDK, iOS SDK, Backend Data Pipelines',
    },
    {
      company: 'Array Health',
      position: 'Software Test Engineer',
      location: 'Seattle, WA',
      dates: '2014/11 to 2015/10',
      summary:
        'Core QA engineer building Gherkin/BDD test alignment, healthcare compliance checklists, and production-feedback loops for a regulated web portal.',
      carlBullets: [
        {
          context:
            'Complex state and federal healthcare regulations and disconnected customer support feedback created high risk of compliance regressions across desktop browsers.',
          action:
            'Mapped the full healthcare portal product stack, collaborated with SDETs to build Gherkin/Cucumber BDD automation frameworks, and bridged QA directly into customer support triage.',
          result:
            'Streamlined regression cycles, accelerated BDD automation onboarding, and ensured production support issues directly generated targeted test coverage.',
          learning:
            'Closing the loop between production support signals and BDD test specifications prevents recurring customer defects.',
        },
      ],
      techStack: 'Gherkin / Cucumber, BrowserStack, Jira, Confluence, Windows, macOS',
    },
    {
      company: 'Microsoft',
      position: 'Software Test Engineer 3, Device & App Compatibility (Windows OS)',
      location: 'Redmond, WA',
      dates: '2011/07 to 2014/09',
      summary:
        'Compatibility subject-matter expert automating OS build flashing, test-bed provisioning, and kernel crash diagnostics across pre-release hardware labs.',
      carlBullets: [
        {
          context:
            'Provisioning unstable pre-release ARM and consumer hardware across hundreds of test machines created severe manual setup queues and blocked weekly OS build verification.',
          action:
            'Wrote PowerShell and Batch automation scripts with Windows Test Technologies (WTT) and HLK to scan hardware specs and flash OS builds overnight, designed a simultaneous hardware coverage matrix, and performed white-box crash analysis with WinDbg symbol builds.',
          result:
            'Saved days of manual lab preparation per cycle, scaled automated provisioning to a new lab of hundreds of devices, isolated kernel-level defects via stack traces, and enabled rapid tester ramp-up across 15+ feature areas.',
          learning:
            'Automating environment provisioning and applying white-box telemetry diagnostics removes infrastructure bottlenecks at scale.',
        },
      ],
      techStack:
        'PowerShell, Batch Scripting, Windows Test Technologies (WTT), HLK, WinDbg, Product Studio',
    },
  ],

  earlierCareerSummary: [
    {
      context:
        'Early telecom, cloud-adjacent, and hardware labs needed repeatable API checks, automated imaging, and scalable E2E certification.',
      action:
        'Validated SOAP APIs and Linux database logs at AT&T Wireless and Medio Systems, built PXE/WMI automated machine-imaging pipelines at Hewlett-Packard and Microsoft Game Studios, and created the Xbox TCR "Rabbit" E2E completion methodology at VMC Consulting.',
      result:
        'Cut OS test-machine setup from hours to minutes, quadrupled Xbox TCR daily certification throughput (from 2-4 to 8-16 titles/day), and delivered clean offshore test handoffs for Microsoft Office Mobile and Mobile Lync.',
      learning:
        'Foundational skills in API log auditing, automated environment provisioning, and structured E2E user journeys transfer directly to modern containerized API pipelines.',
    },
  ],

  earlierRolesTimeline: [
    'Microsoft | Software Test Engineer 3, Office Mobile (2010/11 to 2011/04)',
    'Hewlett-Packard | Software & Hardware QA Engineer (2009/01 to 2010/09)',
    'Medio Systems | Software Test Engineer 3, Mobile Ad APIs (2008/08 to 2008/11)',
    'Microsoft | Software Test Engineer 3, Mobile Lync / Nokia (2007/11 to 2008/06)',
    'AT&T Wireless | Software Test Engineer, SOAP APIs & Linux (2007/08 to 2007/11)',
    'Microsoft | Software Test Engineer 2, Windows Media Center (2006/08 to 2007/08)',
    'NVIDIA | Principal Test Engineer, Mobile Devices & Drivers (2006/02 to 2006/08)',
    'Microsoft | Software Test Engineer, Microsoft Game Studios (2005/08 to 2006/02)',
    'Monolith Productions | Bug Association Rep / Game Master (2005/02 to 2005/07)',
    'VMC Consulting | Software Test Engineer, Xbox TCR (2001/08 to 2005/01)',
    'Keane Inc. | Technical Support Representative (2000/08 to 2001/06)',
    'Nintendo of America | Quality Assurance Engineer (1999/08 to 2000/03)',
  ],

  projects: [
    {
      name: 'SeikoClaw-Harness & Seikojin QA',
      url: 'github.com/Saikojin/seikoclaw-harness',
      description:
        'Multi-model agentic engineering and quality-gating platform developed across Anthropic (Claude), xAI (Grok), OpenAI (GPT/Codex), and Google (Gemini) models. Orchestrates 130+ modular skills, declarative DAG playbooks, isolated Git branch execution with auto-merge verification, AES-GCM secrets management, and deterministic Anti-Soft-Pass quality gates.',
    },
    {
      name: 'Karate Modernization & Pure-ADB Suites (qa-base, Karate_adberrain, karate_androidnow)',
      url: 'github.com/Mr-Thomas-Snyder',
      description:
        'Cross-platform Karate 1.4, Java 11/17, JUnit 5, and Maven frameworks with REST API suites, standalone Karate mock servers, Dockerized Jenkins CI pipelines, Clean Slate deterministic resets, and a Pure-ADB mobile driver that cuts E2E runtime by ~50%.',
    },
    {
      name: 'TalentScout & OpenBrain',
      url: 'github.com/Mr-Thomas-Snyder?tab=repositories',
      description:
        'Scheduled GitHub Actions automation platform and TypeScript 7-tool MCP server with secrets-only CI hygiene, Playwright self-healing selectors, HTTP 429 circuit breakers, and tiered SQLite/ChromaDB semantic memory.',
    },
  ],

  education: {
    institution: 'Self-Directed / Continuous Professional Engineering',
    area: 'Software Quality Architecture, Karate API Automation, CI/CD & Multi-Model Agentic AI Systems',
    dates: '1999 to Present',
    topics:
      'Karate DSL & BDD API Automation | Multi-Model Agentic Workflows (Anthropic, Grok, OpenAI, Gemini) | Model Context Protocol (MCP) | Docker, Kubernetes & AWS Cloud Services | Playwright E2E Automation | WinDbg Kernel Stack Analysis',
  },
};

// ─────────────────────────────────────────────────────────────────────────────
// MARKDOWN GENERATOR
// ─────────────────────────────────────────────────────────────────────────────
function generateMarkdown(data) {
  const b = data.basics;
  const lines = [];

  lines.push(`# ${b.name}`);
  lines.push(`**${b.headline}**`);
  lines.push(`${b.location} | ${b.email} | https://${b.linkedin} | https://${b.githubHarness}`);
  lines.push('');
  lines.push('## Summary');
  lines.push(b.summary);
  lines.push('');
  lines.push('## Core Technical Skills');
  for (const grp of data.skillGroups) {
    lines.push(`- **${grp.category}:** ${grp.items}`);
  }
  lines.push('');
  lines.push('## Professional Experience (CARL Format)');
  for (const job of data.experience) {
    lines.push('');
    lines.push(`### ${job.company} | ${job.position}`);
    lines.push(`*${job.location} | ${job.dates}*`);
    lines.push('');
    lines.push(job.summary);
    lines.push('');
    for (const c of job.carlBullets) {
      lines.push(
        `- **Context:** ${c.context} **Action:** ${c.action} **Result:** ${c.result} **Learning:** ${c.learning}`
      );
    }
    lines.push('');
    lines.push(`**Tech Stack:** ${job.techStack}`);
  }

  lines.push('');
  lines.push('## Earlier Engineering & Quality Career (1999 to 2011)');
  for (const c of data.earlierCareerSummary) {
    lines.push(
      `- **Context:** ${c.context} **Action:** ${c.action} **Result:** ${c.result} **Learning:** ${c.learning}`
    );
  }
  lines.push('');
  lines.push('**Career Timeline:** ' + data.earlierRolesTimeline.join(' ; '));

  lines.push('');
  lines.push('## Selected Karate & Agentic AI Projects');
  for (const p of data.projects) {
    lines.push(`- **${p.name}** (${p.url}): ${p.description}`);
  }

  lines.push('');
  lines.push('## Continuous Technical Development');
  lines.push(`**${data.education.institution}** | ${data.education.area} (${data.education.dates})`);
  lines.push(data.education.topics);
  lines.push('');

  return lines.join('\n');
}

// ─────────────────────────────────────────────────────────────────────────────
// DOCX GENERATOR
// ─────────────────────────────────────────────────────────────────────────────
async function generateDocx(data, outputPath) {
  const b = data.basics;
  const FONT = 'Calibri';
  const NAVY = '102A43';
  const ACCENT = '1E4E79';
  const BODY = '1F2933';
  const MUTED = '52606D';
  const RULE = 'BCCCDC';
  const CALLOUT_BG = 'F0F4F8';

  const children = [];

  const addSectionHeading = (title) => {
    children.push(
      new Paragraph({
        heading: HeadingLevel.HEADING_2,
        spacing: { before: 200, after: 80 },
        keepNext: true,
        border: {
          bottom: {
            color: RULE,
            space: 3,
            style: BorderStyle.SINGLE,
            size: 6,
          },
        },
        children: [
          new TextRun({
            text: title.toUpperCase(),
            bold: true,
            size: 21,
            font: FONT,
            color: NAVY,
          }),
        ],
      })
    );
  };

  const addCarlBullet = (carl) => {
    children.push(
      new Paragraph({
        bullet: { level: 0 },
        spacing: { after: 70, line: 250 },
        children: [
          new TextRun({ text: 'Context: ', bold: true, size: 19, font: FONT, color: ACCENT }),
          new TextRun({ text: `${carl.context} `, size: 19, font: FONT, color: BODY }),
          new TextRun({ text: 'Action: ', bold: true, size: 19, font: FONT, color: ACCENT }),
          new TextRun({ text: `${carl.action} `, size: 19, font: FONT, color: BODY }),
          new TextRun({ text: 'Result: ', bold: true, size: 19, font: FONT, color: ACCENT }),
          new TextRun({ text: `${carl.result} `, size: 19, font: FONT, color: BODY }),
          new TextRun({ text: 'Learning: ', bold: true, size: 19, font: FONT, color: ACCENT }),
          new TextRun({ text: carl.learning, size: 19, font: FONT, color: BODY }),
        ],
      })
    );
  };

  // ── Header ─────────────────────────────────────────────────────────────────
  children.push(
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 40 },
      children: [
        new TextRun({
          text: b.name,
          bold: true,
          size: 36,
          font: FONT,
          color: NAVY,
        }),
      ],
    })
  );

  children.push(
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 60 },
      children: [
        new TextRun({
          text: b.headline,
          bold: true,
          size: 20,
          font: FONT,
          color: ACCENT,
        }),
      ],
    })
  );

  children.push(
    new Paragraph({
      alignment: AlignmentType.CENTER,
      spacing: { after: 140 },
      border: {
        bottom: {
          color: NAVY,
          space: 6,
          style: BorderStyle.SINGLE,
          size: 8,
        },
      },
      children: [
        new TextRun({
          text: `${b.location}  |  ${b.email}  |  ${b.linkedin}  |  ${b.githubHarness}`,
          size: 18,
          font: FONT,
          color: MUTED,
        }),
      ],
    })
  );

  // ── Summary ────────────────────────────────────────────────────────────────
  addSectionHeading('Professional Summary');
  children.push(
    new Paragraph({
      spacing: { after: 120, line: 260 },
      children: [
        new TextRun({
          text: b.summary,
          size: 19,
          font: FONT,
          color: BODY,
        }),
      ],
    })
  );

  // ── Core Technical Skills ──────────────────────────────────────────────────
  addSectionHeading('Core Technical Skills');
  for (const grp of data.skillGroups) {
    children.push(
      new Paragraph({
        spacing: { after: 55, line: 245 },
        children: [
          new TextRun({
            text: `${grp.category}: `,
            bold: true,
            size: 19,
            font: FONT,
            color: NAVY,
          }),
          new TextRun({
            text: grp.items,
            size: 19,
            font: FONT,
            color: BODY,
          }),
        ],
      })
    );
  }

  // ── Professional Experience (CARL) ─────────────────────────────────────────
  addSectionHeading('Professional Experience (CARL Format)');

  for (const job of data.experience) {
    children.push(
      new Paragraph({
        spacing: { before: 140, after: 25 },
        keepNext: true,
        tabStops: [{ type: TabStopType.RIGHT, position: 10800 }],
        children: [
          new TextRun({
            text: `${job.company}  |  ${job.position}`,
            bold: true,
            size: 21,
            font: FONT,
            color: NAVY,
          }),
          new TextRun({
            text: `\t${job.dates}`,
            bold: true,
            size: 18,
            font: FONT,
            color: MUTED,
          }),
        ],
      })
    );

    children.push(
      new Paragraph({
        spacing: { after: 45 },
        keepNext: true,
        children: [
          new TextRun({
            text: `${job.location}  |  `,
            italics: true,
            size: 18,
            font: FONT,
            color: MUTED,
          }),
          new TextRun({
            text: job.summary,
            italics: true,
            size: 18,
            font: FONT,
            color: MUTED,
          }),
        ],
      })
    );

    for (const carl of job.carlBullets) {
      addCarlBullet(carl);
    }

    children.push(
      new Paragraph({
        spacing: { before: 20, after: 80 },
        shading: { type: ShadingType.CLEAR, fill: CALLOUT_BG },
        children: [
          new TextRun({
            text: 'Tech Stack: ',
            bold: true,
            size: 17,
            font: FONT,
            color: ACCENT,
          }),
          new TextRun({
            text: job.techStack,
            size: 17,
            font: FONT,
            color: MUTED,
          }),
        ],
      })
    );
  }

  // ── Earlier Career Foundation (1999 to 2011) ───────────────────────────────
  addSectionHeading('Earlier Engineering & Quality Career (1999 to 2011)');
  for (const carl of data.earlierCareerSummary) {
    addCarlBullet(carl);
  }
  children.push(
    new Paragraph({
      spacing: { before: 40, after: 90, line: 240 },
      children: [
        new TextRun({
          text: 'Prior Roles: ',
          bold: true,
          size: 18,
          font: FONT,
          color: NAVY,
        }),
        new TextRun({
          text: data.earlierRolesTimeline.join('  |  '),
          size: 17,
          font: FONT,
          color: MUTED,
        }),
      ],
    })
  );

  // ── Selected Projects ──────────────────────────────────────────────────────
  addSectionHeading('Selected Karate & Agentic AI Projects');
  for (const proj of data.projects) {
    children.push(
      new Paragraph({
        bullet: { level: 0 },
        spacing: { after: 65, line: 245 },
        children: [
          new TextRun({
            text: `${proj.name} (${proj.url}). `,
            bold: true,
            size: 19,
            font: FONT,
            color: NAVY,
          }),
          new TextRun({
            text: proj.description,
            size: 19,
            font: FONT,
            color: BODY,
          }),
        ],
      })
    );
  }

  // ── Education & Continuous Development ─────────────────────────────────────
  addSectionHeading('Continuous Technical Development');
  children.push(
    new Paragraph({
      spacing: { after: 35 },
      tabStops: [{ type: TabStopType.RIGHT, position: 10200 }],
      children: [
        new TextRun({
          text: `${data.education.institution}  |  ${data.education.area}`,
          bold: true,
          size: 19,
          font: FONT,
          color: NAVY,
        }),
        new TextRun({
          text: `\t${data.education.dates}`,
          size: 18,
          font: FONT,
          color: MUTED,
        }),
      ],
    })
  );
  children.push(
    new Paragraph({
      spacing: { after: 60, line: 240 },
      children: [
        new TextRun({
          text: data.education.topics,
          size: 18,
          font: FONT,
          color: MUTED,
        }),
      ],
    })
  );

  const doc = new Document({
    creator: b.name,
    title: `${b.name} - Software Engineer (Karate API) Resume - CARL`,
    description: 'Custom CARL-format resume for Software Engineer - Karate API (Remote)',
    styles: {
      default: {
        document: {
          run: { font: FONT, size: 19, color: BODY },
        },
      },
    },
    sections: [
      {
        properties: {
          page: {
            margin: { top: 680, right: 720, bottom: 680, left: 720 },
          },
        },
        children,
      },
    ],
  });

  const buffer = await Packer.toBuffer(doc);
  writeFileSync(outputPath, buffer);
}

async function main() {
  if (!existsSync(OUT_DIR)) {
    mkdirSync(OUT_DIR, { recursive: true });
  }

  const docxPath = resolve(OUT_DIR, 'Thomas_Snyder_Software_Engineer_Karate_API_CARL.docx');
  const mdPath = resolve(OUT_DIR, 'Thomas_Snyder_Software_Engineer_Karate_API_CARL.md');

  const mdContent = generateMarkdown(RESUME);
  writeFileSync(mdPath, mdContent, 'utf8');
  await generateDocx(RESUME, docxPath);

  console.log(`Generated DOCX: ${docxPath}`);
  console.log(`Generated MD:   ${mdPath}`);
}

main().catch((err) => {
  console.error('Failed to build Karate API CARL resume:', err);
  process.exit(1);
});
