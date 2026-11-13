import java.util.*;

public class Probe {
    public static String run(String id) {
        Map<String, List<String>> graph = switch (id) {
            case "diamond" -> Map.of("r", List.of("b", "a", "a"), "a", List.of("c"), "b", List.of("c"));
            case "unreachable" -> Map.of("r", List.of("a"), "x", List.of("x"));
            case "cycle" -> Map.of("r", List.of("a"), "a", List.of("r"));
            case "self" -> Map.of("r", List.of("r"));
            case "other-root" -> Map.of("r", List.of("ignored"), "start", List.of("z", "b"), "b", List.of("leaf"));
            case "other-cycle" -> Map.of("r", List.of(), "start", List.of("x"), "x", List.of("start"));
            default -> Map.of();
        };
        String root = switch (id) {
            case "other-root", "other-cycle" -> "start";
            case "other-missing" -> "solo";
            default -> "r";
        };
        try {
            return String.join("/", DependencyPlanner.plan(graph, root));
        } catch (IllegalArgumentException e) {
            return "IllegalArgumentException";
        }
    }
}
