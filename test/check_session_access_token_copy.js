const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const html = fs.readFileSync('web/static/index.html', 'utf8');
const sessionJs = fs.readFileSync('web/static/session.js', 'utf8');

new vm.Script(sessionJs, { filename: 'web/static/session.js' });

assert.equal(
  (html.match(/id="ses-btn-copy-all-tokens"/g) || []).length,
  1,
  'Nút Copy All Access Tokens phải tồn tại đúng một lần',
);
assert.match(sessionJs, /data-action="copy-token"/, 'Thiếu nút copy token trên từng job');
assert.match(sessionJs, /btnCopyAllTokens:\s*\$\('ses-btn-copy-all-tokens'\)/, 'Thiếu DOM ref cho nút copy all');
assert.match(sessionJs, /sessionData\.accessToken\s*\|\|\s*sessionData\.access_token/, 'Phải hỗ trợ cả accessToken và access_token');
assert.match(sessionJs, /tokens\.join\('\\n'\)/, 'Copy all phải ghi mỗi token trên một dòng');
assert.match(sessionJs, /btnCopyAllTokens\.addEventListener\('click', copyAllAccessTokens\)/, 'Thiếu click handler copy all');

console.log('PASS: Get Session có copy token từng tài khoản và copy all access tokens.');