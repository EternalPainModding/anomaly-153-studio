"use strict";

/** Sequential async-safe check runner for tests/*_node_test.js (no fake-green exits). */
function createNodeTestRunner() {
  let passed = 0;
  let failed = 0;
  let chain = Promise.resolve();

  process.on("unhandledRejection", (err) => {
    console.error(
      "FAIL - unhandledRejection:",
      err && err.stack ? err.stack : String(err),
    );
    process.exit(1);
  });

  function check(name, fn) {
    chain = chain.then(async () => {
      try {
        await fn();
        passed += 1;
        console.log(`ok - ${name}`);
      } catch (err) {
        failed += 1;
        console.error(
          `FAIL - ${name}:`,
          err && err.stack ? err.stack : String(err),
        );
      }
    });
  }

  function finish(extraLine) {
    return chain.then(() => {
      console.log(`\n${passed} passed, ${failed} failed`);
      if (extraLine) console.log(extraLine);
      process.exit(failed === 0 ? 0 : 1);
    });
  }

  return { check, finish, get counts() { return { passed, failed }; } };
}

module.exports = { createNodeTestRunner };