import { useQuery } from "@tanstack/react-query";
import { Copy, MessageCircle, UserPlus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/primitives";
import { api } from "@/lib/api";
import { inviteLink, whatsapp } from "@/lib/growth";
import { copyText } from "@/pages/Classes";

/** The student's own invite link, to send to a friend (or a study group) on WhatsApp, and how many joined through it. */
export function InviteCard() {
  const { data } = useQuery({ queryKey: ["invite"], queryFn: api.myInvite, staleTime: 5 * 60_000 });
  if (!data) return null;
  const link = inviteLink(data.code);
  const message = `I use StudyMate to find the exact step where I lose marks in my working, and the earlier idea behind it. Try it: ${link}`;
  return (
    <Card>
      <CardHeader title="Study with a friend" icon={<UserPlus className="h-4 w-4" />}
        subtitle={data.joined ? `${data.joined} friend${data.joined === 1 ? "" : "s"} joined through your link` : "Send your link to a friend or your study group"} />
      <div className="flex flex-wrap gap-2 px-5 pb-5">
        <a href={whatsapp(message)} target="_blank" rel="noreferrer"><Button size="sm" variant="primary" icon={<MessageCircle className="h-3.5 w-3.5" />}>Share on WhatsApp</Button></a>
        <Button size="sm" variant="secondary" onClick={() => copyText(link, "Link copied")} icon={<Copy className="h-3.5 w-3.5" />}>Copy my link</Button>
      </div>
    </Card>
  );
}
