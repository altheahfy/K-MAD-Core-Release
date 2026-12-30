# K-MAD-Core

K-MAD-Coreは、Yuji Kusunokiが考案・設計したK-MADを、複数のAIと進める開発のために実装したWindowsアプリです。本人と複数のAIが協業して開発しました。公開ソースの対象は、Matrix、Standing Core、ワークフロー、MCP／AI連携、UI、Project管理などの公開一覧で指定する部分です。事業運営のプラン管理、ライセンス認証、課金・契約管理は公開範囲外です。公開プレビューの期限情報は公開ソースに含めます。

本体の利用条件は[K-MAD Community License 1.0（日本語）](PREVIEW_LICENSE.ja.txt)、第三者部品はその告知を参照してください。Source Available。通常の商用・受託開発とその成果物の納品に表示義務はなく、第三者にCore機能を提供する場合は適用条文に従い採用表示を掲載します。画面ロゴは不要です。権利確認済み部分の表示は Copyright © 2026 Yuji Kusunoki。寄稿の取り込みは必要な権利手続の整備後に行います。

### Forkと再配布

GitHub上での閲覧とForkは、GitHub利用規約が認める範囲で行えます。この範囲について、K-MAD Community License第3条の個別許諾を別途得る必要はありません。手元での研究、内部での改変と自己ビルドは同ライセンス第2条に従います。

Community Licenseの下では、公開ソースをGitHub外へ再配布する場合、変更を加えたソースを公開する場合（公開Forkを含む）、改変版や自己ビルドを第三者へ配布する場合は、許諾者の事前の個別許諾が必要です。無改変の公式Windows配布物（ZIP・EXE）は、第3条の条件に従って無償で再配布できます。GitHubが自動生成するソースアーカイブは公開ソースとして扱います。

この説明はライセンス本文を変更せず、適用法令またはGitHub利用規約に基づく権利も制限しません。

## Windows無料プレビュー

2027年6月30日まで（7月1日0時JST終了）。Core登録不要、無料、全機能、同時稼働Project数無制限。自動課金はありません。AIサービス契約は別です。期限後も閲覧・取り出し・接続解除ができます。対象版のZIPと内包EXEは公式案内に掲げる二つのSHA-256で個別に照合してください。正式版が遅れる場合は期限前に必要に応じて延長版を案内します。この版の終了日時は自動で変わりません。共用PCでは、他のユーザーが変更できないフォルダを推奨します。

正式版の予定。Freeは登録不要・無料・全機能・同時稼働2件。Proは登録制・有料・同時稼働数無制限。移行時に保存済みProjectは全件保持します。Freeは利用者が2件までを稼働対象として選択・入替でき、非稼働Projectも閲覧・取り出しできます。Pro価格等は確定後に案内します。

## English

K-MAD-Core implements K-MAD, conceived and designed by Yuji Kusunoki, for software development with several AIs. Kusunoki developed it with multiple AI tools. The Source Available inventory identifies the Matrix, Standing Core, workflows, MCP/AI integration, UI and project management components included in the release. Business plan management, license authentication, billing and contract management are outside this source release. The public preview source includes the expiry data.

See the [K-MAD Community License 1.0 (English)](PREVIEW_LICENSE.en.txt) and separate third-party notices. Ordinary commercial development and delivery of the resulting work do not require attribution. Providing Core functionality to third parties is subject to the applicable attribution terms. There is no in-product logo requirement. Copyright notice for rights-verified portions: © 2026 Yuji Kusunoki.

### Forks and redistribution

You may view and fork this repository on GitHub to the extent permitted by the GitHub Terms of Service. You do not need separate individual permission under Section 3 of the K-MAD Community License for that use. Section 2 covers local study, internal modification and self-building.

Under the Community License, you need the Licensor's prior individual permission to redistribute the published source outside GitHub, publish modified source (including in a public fork), or distribute a modified version or self-built package to third parties. You may redistribute the unmodified official Windows packages (ZIP and EXE) free of charge under the conditions in Section 3. Source archives generated automatically by GitHub are treated as published source.

This explanation does not change the license or limit any rights granted under applicable law or the GitHub Terms of Service.

### Windows preview

The Windows preview is free with all features, no Core account and unlimited concurrently active projects. It ends on July 1, 2027 at 00:00 JST. There are no automatic charges; AI services have separate terms. Viewing, export and connection removal remain available afterward. Verify the ZIP and the installer against both SHA-256 values in the official download guidance. An extended preview may be issued before expiry if the full release is delayed. The installed version does not extend automatically. On a shared PC, use a folder other users cannot modify.

The planned full-release Free plan is free, includes all features, needs no registration, and allows two concurrently active projects. The paid Pro plan requires registration and allows unlimited active projects. Migration keeps every project. Free users can choose and swap active projects, and still view or export the others. Pricing and other unconfirmed details will be announced when settled.

### 導入が途中で止まったとき

インストーラーに `CHECK_OR_COPY_FAILED` が表示されたら、Coreと使用中のAIアプリで作業を保存し、アプリを終了してください。導入先のドライブを外していた場合は元に戻してください。原因が分からなくても、照合済みの同じインストーラーを開き、確認済みの同じ場所で**一度だけ**再試行できます。途中まで配置されたファイルは手動で削除しないでください。

再び停止したら試行を終了し、版・発生時刻・直前の操作・表示されたメッセージを添えて[問い合わせ窓口](mailto:altheahfy@gmail.com)へご連絡ください。ZIPまたはEXEの照合不一致、Windowsによる遮断、別の警告がある場合は再試行せず、その場で中止してください。

### If setup stops partway through installation

If the installer displays `CHECK_OR_COPY_FAILED`, save your work in Core and any AI apps you are using, then close those apps. Reconnect the original installation drive if you disconnected it. Even if the cause is unknown, you can open the same verified installer and retry **once**, at the same verified installation location. Leave partially installed files in place.

If setup stops again, stop trying and [contact support](mailto:altheahfy@gmail.com) with the version, time, last action and message shown. If the ZIP or EXE hash does not match, Windows blocks execution, or you see another warning, stop without retrying.

### 承認の確認中 / While an approval is being checked

承認の確認中に、終了や接続停止を選んでも受け付けられないことがあります。表示が変わってからもう一度選んでください。

While Core is checking an approval, it may not respond to Quit or Stop connection. Wait for the display to change, then choose the action again.

### Commercial

Community License 1.0の範囲を超える利用は、利用開始前に許諾者と利用者が締結する個別契約で定めます。対象版、利用範囲、期間、対価その他の条件は当該契約によります。

Use beyond the scope of Community License 1.0 requires an individual agreement between the licensor and the user before that use begins. The agreement sets the covered versions, permitted uses, term, fees, and other conditions.


[Windows版の取得と照合](https://altheahfy.github.io/k-mad-jp-engineers/preview/0.1.0-preview.1.trial.13/index.html#ja-sac) · [Windows download and verification](https://altheahfy.github.io/k-mad-en-engineers/preview/0.1.0-preview.1.trial.13/index.html#en-sac)


| File | Bytes | SHA-256 |
| --- | ---: | --- |
| K-MAD-Core-Preview-0.1.0-preview.1.trial.13-win-x64.zip | 152895495 | c541e46e844445f8a29d7a3b14380ea9e9cfc3bd565f60f49ee79ebe8d56768b |
| K-MAD-Core-Preview-0.1.0-preview.1.trial.13-win-x64.exe | 152853611 | bfd3b93a39452aac45c8e3d93c3c3d8588e32af9e6dccfb71f8eac3a8dd05a04 |


### 利用条件・対応ソース / Terms and corresponding sources

- [FFmpeg-Electron-44.13.3-Windows-x64-source.zip](https://github.com/altheahfy/K-MAD-Core-Release/releases/download/0.1.0-preview.1.trial.13/FFmpeg-Electron-44.13.3-Windows-x64-source.zip)
- [Third-party-notices-and-sources.zip](https://github.com/altheahfy/K-MAD-Core-Release/releases/download/0.1.0-preview.1.trial.13/Third-party-notices-and-sources.zip)
- [PREVIEW_LICENSE.ja.txt](https://github.com/altheahfy/K-MAD-Core-Release/releases/download/0.1.0-preview.1.trial.13/PREVIEW_LICENSE.ja.txt)
- [PREVIEW_LICENSE.en.txt](https://github.com/altheahfy/K-MAD-Core-Release/releases/download/0.1.0-preview.1.trial.13/PREVIEW_LICENSE.en.txt)
