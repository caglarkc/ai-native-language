import java.io.*; import java.nio.charset.StandardCharsets;
public class Launcher {
 public static void main(String[] args) throws Exception {
  PrintStream trusted=System.out;
  System.setOut(new PrintStream(OutputStream.nullOutputStream(),true,StandardCharsets.UTF_8));
  String result=Probe.run(args[1]);
  trusted.println(args[0]+":"+args[1]+":"+java.util.Base64.getEncoder().encodeToString(result.getBytes(StandardCharsets.UTF_8)));
 }
}
