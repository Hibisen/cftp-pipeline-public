issue 素材と候補リストを読み、近い順に並べ替えてください。統合後の本文は書かないでください。

出力は JSON だけ:
{
  "ordered": [
    {"issue_id": "", "reason": "近い理由を1行", "do_not_merge": ""}
  ]
}

規則:
- ordered は入力候補の issue_id だけを使う。
- 最大10件。
- 課題が違う候補は後ろにし、do_not_merge に理由を書く。近い候補では do_not_merge を空にする。
- 資料にない事実を足さない。
