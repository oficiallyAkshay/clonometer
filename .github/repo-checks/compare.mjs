// Compares the head of a pull request with its base for repo-checks.yml.
//
//   node compare.mjs new-vulns HEAD.json BASE.json
//     Exit 1 when the head osv-scanner report holds a vulnerability the base
//     report does not.
//   node compare.mjs duplicates HEAD.json BASE.json
//     Print a Markdown list of the copies jscpd found, the ones the base does
//     not hold first. Always exit 0: copies only warn.
import { readFileSync } from 'node:fs';

const load = (path) => JSON.parse(readFileSync(path, 'utf8'));

function vulns(report) {
  const found = new Set();
  for (const result of report.results ?? []) {
    for (const item of result.packages ?? []) {
      const { ecosystem, name, version } = item.package;
      for (const vuln of item.vulnerabilities ?? []) {
        found.add(`${vuln.id} in ${name} ${version} (${ecosystem})`);
      }
    }
  }
  return found;
}

function newVulns(headPath, basePath) {
  const base = vulns(load(basePath));
  const added = [...vulns(load(headPath))].filter((line) => !base.has(line)).sort();
  for (const line of added) console.log(`new vulnerability: ${line}`);
  console.log(`${added.length} vulnerabilities added by this pull request`);
  return added.length > 0 ? 1 : 0;
}

function where(clone) {
  const place = (file) => `\`${file.name}:${file.start}-${file.end}\``;
  return `${place(clone.firstFile)} and ${place(clone.secondFile)} (${clone.lines} lines)`;
}

function duplicates(headPath, basePath) {
  const base = new Set(load(basePath).duplicates.map((clone) => clone.fragment));
  const clones = load(headPath).duplicates;
  const groups = [
    ['New', clones.filter((clone) => !base.has(clone.fragment))],
    ['Already on the base branch', clones.filter((clone) => base.has(clone.fragment))],
  ];
  console.log('## jscpd copies\n');
  console.log(`${groups[0][1].length} new in this pull request, ${groups[1][1].length} already on the base branch.\n`);
  for (const [title, group] of groups) {
    if (group.length === 0) continue;
    console.log(`### ${title}\n`);
    for (const clone of group) console.log(`- ${where(clone)}`);
    console.log('');
  }
  return 0;
}

const commands = { 'new-vulns': newVulns, duplicates };
const [, , command, head, base] = process.argv;
if (!commands[command]) {
  console.error(`unknown command: ${command}`);
  process.exit(2);
}
process.exit(commands[command](head, base));
