/// 앱이 호출할 백엔드 주소.
/// 다른 서버를 쓰려면 빌드할 때 --dart-define=API_BASE_URL=<주소> 로 바꾼다.
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://academy-text-chatbot.onrender.com',
);
