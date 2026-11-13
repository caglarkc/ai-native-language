import java.util.*;

public class Probe {
    public static String run(String id) {
        switch (id) {
            case "null": return NameNormalizer.normalize(null).toString();
            case "empty": return NameNormalizer.normalize(Arrays.asList(null, " ", "\t")).toString();
            case "unicode": return NameNormalizer.normalize(Arrays.asList("É", "e\u0301", "I", "İ", "z")).toString();
            case "turkish-locale": {
                Locale previous = Locale.getDefault();
                try {
                    Locale.setDefault(Locale.forLanguageTag("tr-TR"));
                    return NameNormalizer.normalize(Arrays.asList("I", "İ", "É", "e\u0301", "z")).toString();
                } finally {
                    Locale.setDefault(previous);
                }
            }
            case "display": return NameDisplay.display(Arrays.asList(" Bob ", "alice", "BOB"));
            case "display-null": return NameDisplay.display(null);
            case "alias": {
                var input = new ArrayList<String>(List.of(" B ", "a"));
                var result = NameNormalizer.normalize(input);
                result.add("z");
                return input.toString() + "|" + result.toString();
            }
            default: throw new IllegalArgumentException();
        }
    }
}
