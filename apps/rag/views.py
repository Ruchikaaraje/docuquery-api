from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from .serializers import AskQuestionSerializer
from .services import answer_question_with_rag

class AskQuestionView(APIView):
    def post(self, request):
        serializer = AskQuestionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["question"]

        result = answer_question_with_rag(user_id=request.user.id, question=question)
        return Response(result, status=status.HTTP_200_OK)
