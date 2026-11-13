import java.util.*; public class VisibleTest { public static void main(String[] a) { if(!NameDisplay.display(List.of(" Bob ","alice")).equals("alice, bob"))throw new AssertionError(); } }
