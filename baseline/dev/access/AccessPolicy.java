public class AccessPolicy {
 public record User(boolean active, boolean exportPermission) {}
 public record Document(boolean readable, boolean archived) {}
 public static boolean canExport(User u, Document d) { return u.active() && u.exportPermission() && d.readable(); }
}
