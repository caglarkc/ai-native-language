public class VisibleTest { public static void main(String[] a) { if (!AccessPolicy.canExport(new AccessPolicy.User(true,true),new AccessPolicy.Document(true,false))) throw new AssertionError(); } }
