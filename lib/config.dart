/// 앱이 호출할 백엔드 주소.
///
/// 기본값은 기말 프로젝트용 Render 서버(/generate-comment, /chat_revise 지원).
/// 다른 서버를 쓰려면 빌드할 때 주소를 넘긴다:
///
///   flutter build apk --release --dart-define=API_BASE_URL=https://다른-서버.onrender.com
///   flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000   (에뮬레이터 → 내 PC의 로컬 서버)
///
/// 예전 서버(https://academy-text-generator-api.onrender.com)에는 /chat_revise가 없다.
const String apiBaseUrl = String.fromEnvironment(
  'API_BASE_URL',
  defaultValue: 'https://academy-text-chatbot.onrender.com',
);
