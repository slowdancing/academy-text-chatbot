import 'dart:async';
import 'dart:convert';

import 'package:http/http.dart' as http;

import '../models/chat_message.dart';
import '../models/student_info.dart';

/// [기능 2] 서버의 AI 자체 평가(LLM-as-judge) 결과 요약.
class CommentEvaluation {
  const CommentEvaluation({
    required this.judgeEnabled,
    required this.attempts,
    required this.passed,
    required this.score,
    required this.feedback,
  });

  final bool judgeEnabled;
  final int attempts; // 몇 번 만에 나온 결과인지 (최대 3)
  final bool passed; // 평가 기준을 통과했는지
  final double? score; // 0~10 (평가 실패 시 null)
  final String feedback; // 평가자의 한 줄 피드백

  factory CommentEvaluation.fromJson(Map<String, dynamic> json) {
    final score = json['score'];
    final attempts = json['attempts'];

    return CommentEvaluation(
      judgeEnabled: json['judge_enabled'] == true,
      attempts: attempts is num ? attempts.toInt() : 1,
      passed: json['passed'] != false,
      score: score is num ? score.toDouble() : null,
      feedback: (json['feedback'] ?? '').toString(),
    );
  }

  /// 화면에 보여 줄 한 줄 요약. 평가를 끈 서버라면 빈 문자열.
  String summary() {
    if (!judgeEnabled) {
      return '';
    }

    final scoreText = score == null ? '-' : score!.toStringAsFixed(0);
    final passText = passed ? '' : ' · 기준 미달 (가장 나은 결과 표시)';
    final feedbackText = feedback.isEmpty ? '' : '\n$feedback';

    return 'AI 검수 $scoreText/10 · $attempts번 시도$passText$feedbackText';
  }
}

/// 서버 응답: 코멘트 + (있으면) 평가 정보
class CommentResult {
  const CommentResult({required this.comment, this.evaluation});

  final String comment;
  final CommentEvaluation? evaluation;
}

class ReportApi {
  ReportApi({required this.baseUrl});

  final String baseUrl;

  /// 대기 시간: Render 무료 플랜이 깨어나는 시간(~50초) + 생성·평가 최대 3회를 고려해 넉넉히.
  static const Duration timeout = Duration(seconds: 120);

  /// [기능 1 + 2] 새 코멘트 생성. recentComments는 겹치지 않게 할 최근 코멘트들.
  Future<CommentResult> generateComment({
    required StudentInfo studentInfo,
    List<String> recentComments = const [],
  }) {
    return _postWithRetry('/generate-comment', {
      ...studentInfo.toJson(),
      'recent_comments': recentComments,
    });
  }

  /// [기능 3] 채팅형 수정. history의 마지막 메시지가 이번 수정 요청(user)이어야 한다.
  Future<CommentResult> chatRevise({
    required StudentInfo studentInfo,
    required String currentComment,
    required List<ChatMessage> history,
  }) {
    return _postWithRetry('/chat_revise', {
      'student_info': studentInfo.toJson(),
      'current_comment': currentComment,
      'history': history.map((message) => message.toJson()).toList(),
    });
  }

  /// 실패하면 한 번 더 시도한다 (Render가 잠에서 깨는 중일 때 대비).
  ///
  /// 단, 시간 초과는 다시 보내지 않는다. 서버는 아직 그 요청을 처리 중이라
  /// 다시 보내면 Gemini 호출이 두 배로 늘고 기다리는 시간도 두 배가 된다.
  Future<CommentResult> _postWithRetry(
    String path,
    Map<String, dynamic> body,
  ) async {
    Exception? lastError;

    for (int attempt = 1; attempt <= 2; attempt++) {
      try {
        return await _post(path, body);
      } on TimeoutException {
        throw Exception(
          '서버 응답이 ${timeout.inSeconds}초 안에 오지 않았습니다. 잠시 후 다시 시도해주세요.',
        );
      } on _NoRetryException catch (e) {
        throw Exception(e.message);
      } on Exception catch (e) {
        lastError = e;

        if (attempt < 2) {
          await Future.delayed(const Duration(milliseconds: 700));
        }
      }
    }

    throw Exception('요청 실패: $lastError');
  }

  Future<CommentResult> _post(String path, Map<String, dynamic> body) async {
    final url = Uri.parse('$baseUrl$path');

    final response = await http
        .post(
          url,
          headers: {
            'Content-Type': 'application/json',
          },
          body: jsonEncode(body),
        )
        .timeout(timeout);

    final decodedBody = utf8.decode(response.bodyBytes);

    if (response.statusCode == 404) {
      // 예전 서버에는 /chat_revise가 없다 → API_BASE_URL 설정을 확인하라고 안내
      throw _NoRetryException(
        '서버에 $path 기능이 없습니다. 새 서버 주소(API_BASE_URL)로 빌드했는지 확인해주세요.',
      );
    }

    if (response.statusCode >= 400 && response.statusCode < 500) {
      // 요청 내용이 잘못된 경우: 다시 보내도 결과가 같다.
      throw _NoRetryException('요청 오류 ${response.statusCode}: $decodedBody');
    }

    if (response.statusCode != 200) {
      throw Exception(
        '서버 오류 ${response.statusCode}: $decodedBody',
      );
    }

    final data = jsonDecode(decodedBody);

    if (data is! Map<String, dynamic> || data['comment'] == null) {
      throw Exception('서버 응답에 comment 값이 없습니다: $decodedBody');
    }

    final evaluation = data['evaluation'];

    return CommentResult(
      comment: data['comment'].toString(),
      evaluation: evaluation is Map<String, dynamic>
          ? CommentEvaluation.fromJson(evaluation)
          : null,
    );
  }
}

/// 다시 보내도 소용없는 오류 (404, 잘못된 요청 등).
class _NoRetryException implements Exception {
  const _NoRetryException(this.message);

  final String message;

  @override
  String toString() => message;
}
