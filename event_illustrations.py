"""Presentation-only illustrations for verified pages without an individual image."""
import re
import unicodedata

GENRES = ("marche", "festival", "exhibition", "food", "nature", "sports", "croquette", "general", "exercise", "music", "craft")
RULES = (
    ("croquette", r"コロッケ(?:フェス|まつり|祭り|フェア)"),
    ("marche", r"マルシェ|マルシエ|\bmarche\b|手[づ作]くり市|手作り市|クラフト市|クラフト展|朝市|蚤の市"),
    ("sports", r"マラソン|ランニング|駅伝|ロードレース|ジョギング"),
    ("exhibition", r"展覧会|企画展|特別展|収蔵品展|美術展|写真展|絵画展|個展|作品展|書道展|街角に息づく芹沢デザイン|秘密のメッセージ"),
    ("nature", r"自然観察|里山体験|紅葉|ハイキング|森林散策|自然散策|バードウォッチング|野鳥観察|植物観察|ネイチャーワールド|茶畑ウォーク"),
    ("food", r"グルメフェス|フードフェス|食フェス|キッチンカー|食の祭典|物産フェア|ご当地グルメ"),
    ("exercise", r"スポーツクラブ|体操|バドミントン|テニス|卓球|ストレッチ|ピラティス|ヨ[ガー]|エアロ|体力(?:アップ|づくり)|キッズ陸上|ワン・ツー・スリー|筋トレ|ボール運動|トランポリン|ZUMBA|フィットネス|リズムトレーニング"),
    ("music", r"コンサート|演奏会|音楽祭|弾き語り|アンサンブル|オーケストラ|ピアノ|吹奏楽|バンドフェス|ライブ公演|おんがく"),
    ("craft", r"折り紙|工作|クラフト教室|手芸|ものづくり|陶芸教室|リース教室|ペーパークラフト|オーナメントを作"),
    ("festival", r"お祭り|盆踊り|夏祭り|秋祭り|春祭り|納涼祭|秋まつり|夏まつり|春まつり|大祭|神社.{0,12}祭"),
)
MATCHERS = tuple((key, re.compile(pattern, re.I)) for key, pattern in RULES)


def genre_asset(title, tags=""):
    value = unicodedata.normalize("NFKC", (title or "") + " " + (tags or ""))
    key = next((key for key, pattern in MATCHERS if pattern.search(value)), "general")
    return f"genre-{key}.webp"
