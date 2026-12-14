/// 코멘트 수정 채팅의 메시지 하나.
///
/// - role 'user'      : 선생님의 수정 요청 (오른쪽 말풍선)
/// - role 'assistant' : 요청을 반영한 AI 수정본 (왼쪽 말풍선)
class ChatMessage {
  const ChatMessage({required this.role, required this.content});

  final String role;
  final String content;

  bool get isUser => role == 'user';

  Map<String, String> toJson() => {'role': role, 'content': content};
}
