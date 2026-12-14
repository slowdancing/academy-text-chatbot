import 'package:shared_preferences/shared_preferences.dart';

/// [기능 1] 최근에 생성한 코멘트를 휴대폰에 저장해 두는 곳.
///
/// 다음에 코멘트를 생성할 때 이 목록을 서버에 recent_comments로 보내면,
/// AI가 "이미 보낸 코멘트와 겹치지 않게" 새로 쓴다.
///
/// 두 가지 목록을 저장한다 (각각 최근 [maxPerList]개).
/// - 학생별 목록: 같은 학생에게 매달 같은 말을 반복하지 않도록
/// - 전체 목록  : 같은 달에 여러 학생에게 비슷한 문자가 가지 않도록
class CommentHistoryStore {
  static const int maxPerList = 5;
  static const String _allKey = 'recent_comments_all';

  static String _studentKey(String studentName) =>
      'recent_comments_student_$studentName';

  /// 서버에 보낼 최근 코멘트들. 이 학생 것을 먼저(최신순), 그다음 다른 학생 것(최신순).
  Future<List<String>> loadRecent(String studentName) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final name = studentName.trim();

      final byStudent = name.isEmpty
          ? <String>[]
          : (prefs.getStringList(_studentKey(name)) ?? <String>[]);
      final all = prefs.getStringList(_allKey) ?? <String>[];

      final merged = <String>[];
      for (final comment in [...byStudent.reversed, ...all.reversed]) {
        if (!merged.contains(comment)) {
          merged.add(comment);
        }
      }
      return merged;
    } catch (_) {
      // 저장소를 못 읽어도 코멘트 생성은 계속되어야 하므로 빈 목록을 돌려준다.
      return <String>[];
    }
  }

  /// 새로 생성한 코멘트를 학생별 목록과 전체 목록에 추가한다.
  Future<void> add(String studentName, String comment) async {
    final text = comment.trim();
    if (text.isEmpty) {
      return;
    }

    try {
      final prefs = await SharedPreferences.getInstance();
      final name = studentName.trim();

      await _push(prefs, _allKey, text);
      if (name.isNotEmpty) {
        await _push(prefs, _studentKey(name), text);
      }
    } catch (_) {
      // 저장 실패는 무시한다 (다음 생성 때 다양성 정보가 조금 줄어들 뿐).
    }
  }

  /// 목록 끝에 추가하고, [maxPerList]개를 넘으면 가장 오래된 것부터 지운다.
  Future<void> _push(SharedPreferences prefs, String key, String text) async {
    final list = prefs.getStringList(key) ?? <String>[];
    list.remove(text);
    list.add(text);

    while (list.length > maxPerList) {
      list.removeAt(0);
    }

    await prefs.setStringList(key, list);
  }
}
