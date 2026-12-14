/// 폼에 입력한 학생 정보. 서버로 보낼 때 snake_case JSON으로 바꾼다.
///
/// 키 이름은 backend/schemas.py의 StudentInfo와 반드시 같아야 한다.
class StudentInfo {
  const StudentInfo({
    required this.studentName,
    required this.grade,
    required this.week,
    required this.attendance,
    required this.books,
    required this.units,
    required this.homeworkSubmit,
    required this.homeworkQuality,
    required this.attitude,
    required this.testResults,
    required this.weakPoints,
    required this.plan,
    required this.referenceNote,
  });

  final String studentName;
  final String grade;
  final String week;
  final String attendance;
  final String books;
  final List<String> units;
  final String homeworkSubmit;
  final String homeworkQuality;
  final String attitude;
  final List<Map<String, dynamic>> testResults;
  final String weakPoints;
  final String plan;
  final String referenceNote;

  Map<String, dynamic> toJson() => {
        'student_name': studentName,
        'grade': grade,
        'week': week,
        'attendance': attendance,
        'books': books,
        'units': units,
        'homework_submit': homeworkSubmit,
        'homework_quality': homeworkQuality,
        'attitude': attitude,
        'test_results': testResults,
        'weak_points': weakPoints,
        'plan': plan,
        'reference_note': referenceNote,
      };
}
