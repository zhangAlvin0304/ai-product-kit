#!/usr/bin/env node
'use strict';
const fs = require('node:fs');
const engine = require('../app/core.js');

const args = process.argv.slice(2);
const [input, mode = '--markdown'] = args;
if (!input || args.length > 2 || !['--json', '--markdown', '--check', '--project'].includes(mode)) {
  console.error(
    'node tools/evaluate.js <项目.json | --demo> [--markdown | --json | --project | --check]',
  );
  process.exitCode = 2;
} else {
  try {
    const raw = input === '--demo' ? engine.sample() : JSON.parse(fs.readFileSync(input, 'utf8'));
    const project = engine.validate(raw);
    const summary = engine.assess(project);
    if (mode === '--markdown') process.stdout.write(engine.report(project));
    else if (mode === '--project') console.log(JSON.stringify(project, null, 2));
    else if (mode === '--json')
      console.log(JSON.stringify({ ...summary, demo: project.demo }, null, 2));
    else {
      console.log(summary.state);
      if (project.demo || !summary.ready || !summary.complete) process.exitCode = 1;
    }
  } catch (err) {
    console.error(err instanceof SyntaxError ? 'JSON 语法错误' : err.message);
    process.exitCode = 2;
  }
}
