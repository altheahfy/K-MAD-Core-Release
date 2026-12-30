'use strict';

function description(status, english) {
 const expires = status.expiresUtc;
 let shown = null;
 if (expires) {
  try {
   shown = new Intl.DateTimeFormat(english ? 'en' : 'ja', {
    dateStyle: 'long', timeStyle: 'long', timeZone: status.timeZone
   }).format(new Date(expires));
  } catch {
   shown = expires;
  }
 }
 if (english) {
  const heading = shown ? `Preview ends ${shown} (${status.timeZone}).` : 'The preview end time could not be verified.';
  return `${heading}\n${status.active ? '' : 'Development is disabled. '}You can view and export existing project files after the preview ends. Check the official release information for the full version and how to continue development.`;
 }
 const heading = shown ? `プレビュー終了日時 ${shown}（${status.timeZone}）` : 'プレビューの終了日時を確認できません。';
 return `${heading}\n${status.active ? '' : '開発操作は停止しています。'}期限後も既存Projectは閲覧・取り出しできます。開発を続けるには、公式の配布案内で正式版への更新方法を確認してください。`;
}

module.exports = {description};
