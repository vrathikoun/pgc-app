import 'package:intl/intl.dart';

/// Carnet de cours en cours de validité (GET /members/me/packs).
class CoursePack {
  final int creditsRemaining;
  final DateTime expiresAt;

  CoursePack({required this.creditsRemaining, required this.expiresAt});

  factory CoursePack.fromJson(Map<String, dynamic> json) => CoursePack(
        creditsRemaining: (json['credits_remaining'] as num?)?.toInt() ?? 0,
        expiresAt: DateTime.parse(json['expires_at'] as String).toLocal(),
      );
}

/// Total des cours restants, tous carnets confondus.
int packCreditsTotal(List<CoursePack> packs) =>
    packs.fold(0, (sum, p) => sum + p.creditsRemaining);

/// Lignes affichées sous le solde : quand expirent les cours restants.
/// « Expire le » et non « valable jusqu'au » : un carnet expire à l'heure de
/// son achat, pas à minuit.
List<String> packExpiryLines(List<CoursePack> packs) {
  final open = packs.where((p) => p.creditsRemaining > 0).toList();
  if (open.isEmpty) {
    return [packs.length > 1 ? 'Carnets épuisés' : 'Carnet épuisé'];
  }
  String date(CoursePack p) => DateFormat('dd/MM/yyyy').format(p.expiresAt);
  if (open.length == 1) return ['Expire le ${date(open.first)}'];
  return [
    for (final p in open)
      p.creditsRemaining > 1
          ? '${p.creditsRemaining} cours expirent le ${date(p)}'
          : '1 cours expire le ${date(p)}'
  ];
}
